"""A fake OpenAI-compatible streaming server (aiohttp) for driving the real bmx.py client in tests. It answers
/v1/models and /v1/chat/completions with server-sent events carrying running token counts, like vLLM."""
import asyncio
import json
import re
import threading

from aiohttp import web


async def models(request):
    return web.json_response({"data": [{"id": "fake-model"}]})


async def completions(request):
    body = await request.json()
    prompt = body["messages"][0]["content"]
    tag = re.match(r"\[bmx (\S+) (\S+) (\d+)\]", prompt)
    who = "%s%s" % (tag.group(2), tag.group(3)) if tag else "x"
    n = min(body.get("max_tokens", 100), request.app["tokens"])
    resp = web.StreamResponse(headers={"Content-Type": "text/event-stream"})
    await resp.prepare(request)
    ptoks = max(1, len(prompt) // 4)
    for k in range(1, n + 1):
        chunk = {"choices": [{"delta": {"content": "%s_%d " % (who, k)}}],
                 "usage": {"prompt_tokens": ptoks, "completion_tokens": k, "prompt_tokens_details": {"cached_tokens": 0}}}
        await resp.write(b"data: " + json.dumps(chunk).encode() + b"\n\n")
        await asyncio.sleep(0.002)
    await resp.write(b"data: " + json.dumps({"choices": [], "usage": {"prompt_tokens": ptoks, "completion_tokens": n}}).encode() + b"\n\n")
    await resp.write(b"data: [DONE]\n\n")
    return resp


def make_app(tokens=60):
    app = web.Application()
    app["tokens"] = tokens
    app.router.add_get("/v1/models", models)
    app.router.add_post("/v1/chat/completions", completions)
    return app


class FakeServer:
    """Runs the fake endpoint on a free port in a background thread. Use as a context manager; .base is its root URL."""

    def __init__(self, tokens=60):
        self.tokens = tokens
        self.base = None

    def __enter__(self):
        ready = threading.Event()

        def run():
            self.loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self.loop)
            runner = web.AppRunner(make_app(self.tokens))
            self.loop.run_until_complete(runner.setup())
            site = web.TCPSite(runner, "127.0.0.1", 0)
            self.loop.run_until_complete(site.start())
            self.base = "http://127.0.0.1:%d" % site._server.sockets[0].getsockname()[1]
            self.runner = runner
            ready.set()
            self.loop.run_forever()
            self.loop.run_until_complete(runner.cleanup())

        self.thread = threading.Thread(target=run, daemon=True)
        self.thread.start()
        ready.wait(10)
        return self

    def __exit__(self, *a):
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(10)
