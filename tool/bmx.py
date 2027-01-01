#!/usr/bin/env python3
"""bmx: the Benchmaxxing bench tool. https://benchmaxxing.io

Runs the Benchmaxxing suite against any OpenAI-compatible streaming endpoint (vLLM, SGLang, llama.cpp, Flare,
TensorRT-LLM, Ember, ...), records every token with its arrival time, and writes a run bundle you can submit. The server
recomputes every number from the bundle; nothing you type is taken as a result.

  pip install aiohttp
  python3 bmx.py run --base http://127.0.0.1:8000 --hf-id Qwen/Qwen3-32B --quant FP8 --key bmx_... --submit
  python3 bmx.py run --base http://127.0.0.1:8000 --scenes c1,c8 --out test.bmx.gz      # no key: local only
  python3 bmx.py run --base http://127.0.0.1:8000 --scenes high --hf-id ... --submit    # c1..c1024 for DP/EP engines
  python3 bmx.py submit run.bmx.gz --key bmx_...

Scenes (bmx-suite-1): c1 c8 c16 c32 c64 run N different coding tasks at once; optional high-concurrency scenes
c128 c256 c512 c1024 scale up to 1,024 simultaneous agents with shorter output caps; ctx32k runs 16 code reviews over
about 32K tokens of real source each; ctx128k runs one review over about 125K tokens. Every prompt starts with a
unique line, so nothing comes from a prefix cache. Temperature 0, thinking off, fixed output caps.
Licence: MIT.
"""
import argparse
import glob
import gzip
import hashlib
import json
import os
import platform
import re
import secrets
import shutil
import subprocess
import sys
import time
import urllib.request

VERSION = "1.2.0"
API = os.environ.get("BMX_API", "https://benchmaxxing.io")
SUITE = "bmx-suite-1"
CORPUS_SHA256 = None  # filled from the server's suite description; checked after download

TASKS = [
    "a thread-safe LRU cache with per-entry TTL and hit/miss counters",
    "a token-bucket rate limiter with burst capacity and a refill clock that can be mocked in tests",
    "a parser for RFC 4180 CSV that handles quoted fields, escaped quotes and CRLF line endings",
    "a priority job queue with retries, exponential backoff and a dead-letter list",
    "a trie with insert, prefix search and fuzzy lookup within edit distance 1",
    "a consistent-hashing ring with virtual nodes and rebalancing stats",
    "an interval tree that answers 'which intervals overlap this point' queries",
    "a minimal JSON tokenizer and recursive-descent parser with line and column error messages",
    "a circuit breaker with closed, open and half-open states and a sliding failure window",
    "a bloom filter sized from a target false-positive rate, with a union operation",
    "Dijkstra's shortest path over an adjacency list, returning the path as well as the cost",
    "a log-structured key-value store with an in-memory index and compaction",
    "a semantic-version parser and comparator that follows semver 2.0.0 precedence rules",
    "a cron expression parser that returns the next five fire times after a given instant",
    "a Markdown-to-HTML converter for headings, emphasis, links, lists and fenced code",
    "a weighted round-robin load balancer with health checks and connection draining",
]
LANGS = ["Python", "Rust", "Go", "TypeScript"]
# 16 tasks x 4 languages x 16 variants = 1,024 distinct deterministic prompts. Variant 0 is empty so streams 0..63
# (all of c1..c64) keep byte-identical prompts and hashes with earlier bmx-suite-1 runs.
VARIANTS = [
    "",
    "Use an explicit builder pattern for configuration and include edge-case tests.",
    "Include structured logging hooks and avoid unnecessary allocations on the hot path.",
    "Expose an async interface and test concurrent cancellation cleanly.",
    "Support JSON serialization and deserialization with strict input validation.",
    "Bound memory usage strictly and add explicit eviction callbacks and counters.",
    "Use immutable state snapshots with pure transition helpers where practical.",
    "Support pluggable clock injection and deterministic replay tests.",
    "Define fine-grained typed error variants and round-trip property tests.",
    "Support batch operations alongside single-item calls with partial-failure reporting.",
    "Add a thread-safe statistics snapshot and reset method.",
    "Use a compact contiguous or slab-backed storage layout with explicit bounds checks.",
    "Support graceful shutdown draining and per-operation timeout enforcement.",
    "Expose a cursor-paginated iterator API over stored entries.",
    "Include defensive validation against malformed inputs and numeric overflow.",
    "Support namespace partitioning with per-partition quotas and isolation tests.",
]
CTX_TASK = ("Above is source code from Python's standard library. Review it as a senior engineer: name the three most "
            "important design decisions it makes, then write a short, complete, runnable example that uses its public "
            "API in a realistic way. Be concrete.")
SCENES = {
    "c1": {"streams": 1, "max_tokens": 1100, "title": "1 agent"},
    "c8": {"streams": 8, "max_tokens": 1100, "title": "8 agents at once"},
    "c16": {"streams": 16, "max_tokens": 1100, "title": "16 agents at once"},
    "c32": {"streams": 32, "max_tokens": 1100, "title": "32 agents at once"},
    "c64": {"streams": 64, "max_tokens": 1100, "title": "64 agents at once"},
    "c128": {"streams": 128, "max_tokens": 550, "title": "128 agents at once", "high": True},
    "c256": {"streams": 256, "max_tokens": 300, "title": "256 agents at once", "high": True},
    "c512": {"streams": 512, "max_tokens": 180, "title": "512 agents at once", "high": True},
    "c1024": {"streams": 1024, "max_tokens": 120, "title": "1,024 agents at once", "high": True},
    "ctx32k": {"streams": 16, "max_tokens": 900, "ctx_chars": 108000, "title": "16 agents, 32K context each"},
    "ctx128k": {"streams": 1, "max_tokens": 1500, "ctx_chars": 430000, "title": "1 agent, 125K-token codebase"},
}
DEFAULT_SCENES = "c1,c8,c16,c32,c64,ctx32k,ctx128k"
SCENE_PRESETS = {
    "default": DEFAULT_SCENES.split(","),
    "high": ["c1", "c8", "c16", "c32", "c64", "c128", "c256", "c512", "c1024"],
    "all": list(SCENES),
}


def expand_scenes(spec):
    """Expand preset names ('default', 'high', 'all') and comma-separated scene ids, preserving order without dups."""
    out, seen = [], set()
    for part in (s.strip() for s in spec.split(",") if s.strip()):
        for item in SCENE_PRESETS.get(part, [part]):
            if item not in seen:
                seen.add(item); out.append(item)
    return out


def task_label(i):
    return "%s · %s" % (LANGS[(i // len(TASKS)) % len(LANGS)], TASKS[i % len(TASKS)])


def build_prompt(scene, i, nonce, corpus=None):
    """The exact prompt for stream i of a scene. The server rebuilds this to check prompt hashes."""
    head = "[bmx %s %s %d]\n" % (nonce, scene, i)
    sp = SCENES[scene]
    if "ctx_chars" in sp:
        n = sp["ctx_chars"]
        off = (i * n) % (len(corpus) - n)
        return head + corpus[off:off + n] + "\n\n" + CTX_TASK
    base = ("Write %s in %s. Production quality: types, error handling, and unit tests. Output the code with "
            "brief comments, no long preamble." % (TASKS[i % len(TASKS)], LANGS[(i // len(TASKS)) % len(LANGS)]))
    variant = VARIANTS[(i // (len(TASKS) * len(LANGS))) % len(VARIANTS)]
    return head + (base + " " + variant if variant else base)


def shared_head(scene, nonce):
    """The part of build_prompt's first line that every stream of a scene shares. A prefix cache may legitimately
    reuse it (plus the chat template) across streams; the server's cold check allows for exactly that."""
    return "[bmx %s %s " % (nonce, scene)


def sha(s):
    return hashlib.sha256(s.encode()).hexdigest()


# ---------- system and engine detection ----------
def sh(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=10).stdout.strip()
    except Exception:
        return ""


# AMD and Intel GPUs, read from the kernel (sysfs) so no vendor tool is required. Tests point BMX_SYSFS_DRM at a fake tree.
SYSFS_DRM = os.environ.get("BMX_SYSFS_DRM", "/sys/class/drm")
GPU_VENDORS = {"0x1002": "AMD", "0x8086": "Intel"}


def _read(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return None


def _num(path):
    try:
        return float(_read(path))
    except (TypeError, ValueError):
        return None


def _walk(o):
    """Every dict inside a parsed JSON document (vendor tools nest theirs differently from version to version)."""
    if isinstance(o, dict):
        yield o
        for v in o.values():
            yield from _walk(v)
    elif isinstance(o, list):
        for v in o:
            yield from _walk(v)


def _tool_names():
    """PCI address -> marketing name (and VRAM bytes where the tool gives it), from whichever vendor tool is
    installed: amd-smi, rocm-smi or xpu-smi. Their JSON layouts differ by version, so each GPU entry is found as the
    outermost object holding exactly one PCI address, and its name is taken from anywhere inside that entry."""
    bdf_keys = ("bdf", "pci bus", "pci_bdf_address", "pci_bdf")
    name_keys = ("market_name", "card series", "device_name", "product_name")

    def vals(d, keys):
        return [str(v) for x in _walk(d) for k, v in x.items()
                if str(k).lower() in keys and v not in (None, "") and str(v).upper() not in ("N/A", "NA")]
    found = {}
    for cmd in (["amd-smi", "static", "--asic", "--bus", "--json"],
                ["rocm-smi", "--showproductname", "--showbus", "--json"],
                ["xpu-smi", "discovery", "-j"]):
        if not shutil.which(cmd[0]):
            continue
        try:
            doc = json.loads(sh(cmd) or "null")
        except ValueError:
            continue
        for d in _walk(doc):
            bdfs = {b.lower() for b in vals(d, bdf_keys)}
            names = vals(d, name_keys)
            if len(bdfs) != 1 or not names:
                continue
            bdf = bdfs.pop()
            key = bdf if bdf.count(":") == 2 else "0000:" + bdf
            if key not in found:
                vram = vals(d, ("memory_physical_size_byte",))
                found[key] = {"name": names[0], "vram": vram[0] if vram else None}
    return found


def _lspci_name(pci, vendor):
    """'Navi 48 [Radeon AI PRO R9700]' -> 'AMD Radeon AI PRO R9700'; 'Battlemage G21 [Arc B580]' -> 'Intel Arc B580'."""
    if not shutil.which("lspci"):
        return None
    f = re.findall(r'"([^"]*)"', sh(["lspci", "-mm", "-s", pci]))  # slot "class" "vendor" "device" ...: slot unquoted
    if len(f) < 3:
        return None
    br = re.findall(r"\[([^\]]+)\]", f[2])
    name = br[-1] if br else f[2]
    return name if name.lower().startswith(vendor.lower()) else vendor + " " + name


def sysfs_gpus():
    """AMD and Intel GPUs on this machine: [{name, vram_gb, power_limit_w, driver, hwmon, busy}], in card order.
    Leaves out server management chips (other vendors), Intel integrated graphics (no hwmon, discrete Arc cards have
    one) and a CPU's own AMD graphics when a discrete card is present."""
    cards = [c for c in glob.glob(os.path.join(SYSFS_DRM, "card*")) if re.fullmatch(r"card\d+", os.path.basename(c))]
    out = []
    for card in sorted(cards, key=lambda c: int(os.path.basename(c)[4:])):
        dev = os.path.join(card, "device")
        vendor = GPU_VENDORS.get(_read(dev + "/vendor") or "")
        if not vendor or not (_read(dev + "/class") or "").startswith("0x03"):
            continue
        hw = sorted(glob.glob(dev + "/hwmon/hwmon*"))
        hw = hw[0] if hw else None
        if vendor == "Intel" and not hw:
            continue
        lim = None
        for f in ("power1_cap", "power1_max", "power1_rated_max"):
            v = _num("%s/%s" % (hw, f)) if hw else None
            if v:
                lim = round(v / 1e6); break
        drv = os.path.basename(os.path.realpath(dev + "/driver")) if os.path.exists(dev + "/driver") else None
        out.append({"vendor": vendor, "pci": os.path.basename(os.path.realpath(dev)).lower(), "devid": _read(dev + "/device"),
                    "name": _read(dev + "/product_name") or None, "vram": _num(dev + "/mem_info_vram_total"),
                    "power_limit_w": lim, "driver": drv, "hwmon": hw,
                    "busy": dev + "/gpu_busy_percent" if os.path.exists(dev + "/gpu_busy_percent") else None})
    if any(g["vendor"] == "AMD" and (g["vram"] or 0) >= 4 * 2 ** 30 for g in out):
        out = [g for g in out if g["vendor"] != "AMD" or (g["vram"] or 0) >= 2 * 2 ** 30]
    tools = _tool_names() if out else {}
    for g in out:
        t = tools.get(g["pci"]) or {}
        g["name"] = g["name"] or t.get("name") or _lspci_name(g["pci"], g["vendor"]) or (
            "%s GPU %s" % (g["vendor"], g["devid"] or g["pci"]))
        if not g["vram"] and t.get("vram"):
            try:
                g["vram"] = float(t["vram"])
            except (TypeError, ValueError):
                pass
        g["vram_gb"] = round(g["vram"] / 2 ** 30) if g["vram"] else None
    return out


def sysfs_power(g, last):
    """Watts now for one sysfs GPU: hwmon power (amdgpu), or the rate of the energy counter (Intel Arc). The first
    energy reading only primes the counter and returns None."""
    hw = g["hwmon"]
    if not hw:
        return None
    for f in ("power1_input", "power1_average"):
        v = _num(hw + "/" + f)
        if v is not None:
            return v / 1e6
    e = _num(hw + "/energy1_input")
    if e is None:
        return None
    now, prev = time.monotonic(), last.get(hw)
    last[hw] = (now, e)
    if not prev or now <= prev[0] or e < prev[1]:
        return None
    return (e - prev[1]) / 1e6 / (now - prev[0])


def detect_system():
    s = {"os": platform.platform(), "python": platform.python_version()}
    try:
        for line in (_read("/etc/os-release") or "").splitlines():
            if line.startswith("PRETTY_NAME="):
                s["os"] = line.split("=", 1)[1].strip().strip('"')
    except OSError:
        pass
    cpu = ""
    for line in (_read("/proc/cpuinfo") or "").splitlines():
        if line.startswith("model name"):
            cpu = line.split(":", 1)[1].strip(); break
    if not cpu:  # macOS, or a /proc without model names
        cpu = sh(["sysctl", "-n", "machdep.cpu.brand_string"]) or platform.processor()
    s["cpu"] = cpu
    try:
        for line in (_read("/proc/meminfo") or "").splitlines():
            if line.startswith("MemTotal"):
                s["ram_gb"] = round(int(line.split()[1]) / 1048576)
    except OSError:
        pass
    if shutil.which("nvidia-smi"):
        rows = [r.split(", ") for r in sh(["nvidia-smi", "--query-gpu=name,memory.total,power.limit,driver_version",
                                            "--format=csv,noheader,nounits"]).splitlines() if r]
        if rows:
            s["gpus"] = [{"name": r[0], "vram_gb": round(float(r[1]) / 1024), "power_limit_w": float(r[2])}
                         for r in rows if len(r) >= 4]
            s["driver"] = rows[0][3]
            s["power_source"] = "nvidia-smi"
    if not s.get("gpus"):
        sg = sysfs_gpus()
        if sg:
            s["gpus"] = [{"name": g["name"], "vram_gb": g["vram_gb"], "power_limit_w": g["power_limit_w"]} for g in sg]
            s["driver"] = "%s (kernel %s)" % ("/".join(sorted({g["driver"] for g in sg if g["driver"]})) or "?", platform.release())
            s["power_source"] = "/".join(sorted({"amdgpu hwmon" if g["vendor"] == "AMD" else "Intel hwmon"
                                                 for g in sg if g["hwmon"]})) or None
    return s


COUNTERS = {  # engine: (generated tokens, prompt tokens) counter names; label sets are summed
    "flare": ("flare_generated_tokens_total", "flare_prefill_tokens_total"),
    "ember": ("ember_decode_tokens_total", "ember_prefill_tokens_total"),
    "vllm": ("vllm:generation_tokens_total", "vllm:prompt_tokens_total"),
    "sglang": ("sglang:generation_tokens_total", "sglang:prompt_tokens_total"),
    "llama.cpp": ("llamacpp:tokens_predicted_total", "llamacpp:prompt_tokens_total"),
}


def get(url, timeout=10):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "bmx/" + VERSION}), timeout=timeout) as r:
        return r.read().decode(errors="replace")


def detect_engine(base):
    e = {"name": None, "version": None}
    try:
        m = get(base + "/metrics")
    except Exception:
        m = ""
    for name, (g, _) in COUNTERS.items():
        if g in m:
            e["name"] = name; break
    for path, key in (("/version", "version"), ("/get_server_info", "version")):
        try:
            v = json.loads(get(base + path)).get(key)
            if v:
                e["version"] = str(v); break
        except Exception:
            pass
    return e


def read_counters(text, engine):
    if engine not in COUNTERS:
        return None
    out = []
    for name in COUNTERS[engine]:
        rx = re.compile(r"^" + re.escape(name) + r"(?:\{[^}]*\})?\s+([0-9.e+]+)", re.M)
        out.append(sum(float(v) for v in rx.findall(text)))
    return out


# ---------- the run ----------

async def sample_gpus(stop, t0, out):
    """Append [t, [watts per GPU], [busy % per GPU]] every 250 ms until stop is set: nvidia-smi when present, else
    AMD and Intel cards through sysfs."""
    import asyncio
    if shutil.which("nvidia-smi"):
        p = await asyncio.create_subprocess_exec("nvidia-smi", "--query-gpu=index,power.draw,utilization.gpu",
                                                 "--format=csv,noheader,nounits", "-lms", "250",
                                                 stdout=asyncio.subprocess.PIPE)
        row = {}
        while not stop.is_set():
            try:
                line = await asyncio.wait_for(p.stdout.readline(), 1.0)
            except asyncio.TimeoutError:
                continue
            try:
                idx, pw, ut = [x.strip() for x in line.decode().split(",")]
                idx = int(idx)
            except ValueError:
                continue
            if idx in row:  # a full sweep of every GPU
                out.append([round(time.perf_counter() - t0, 3), [row[k][0] for k in sorted(row)],
                            [row[k][1] for k in sorted(row)]]); row = {}
            row[idx] = (float(pw) if pw.replace(".", "").isdigit() else 0.0, float(ut) if ut.isdigit() else 0.0)
        p.terminate()
        await p.wait()  # reap it inside this scene's loop, so nothing is left for asyncio to close later
        return
    sg = [g for g in sysfs_gpus() if g["hwmon"]]
    if not sg:
        return
    last = {}
    while not stop.is_set():
        w = [sysfs_power(g, last) for g in sg]
        if None not in w:
            out.append([round(time.perf_counter() - t0, 3), [round(x, 1) for x in w],
                        [_num(g["busy"]) or 0.0 if g["busy"] else 0.0 for g in sg]])
        await asyncio.sleep(0.25)

async def run_scene(base, model, scene, nonce, corpus, engine, gpu_local, think_kwarg, api_key_hdr):
    import asyncio
    import aiohttp
    sp = SCENES[scene]
    prompts = [build_prompt(scene, i, nonce, corpus) for i in range(sp["streams"])]
    recs = [{"i": i, "label": task_label(i) if "ctx_chars" not in sp else "review slice %d" % (i + 1),
             "prompt_sha256": sha(p), "events": [], "ttft": None} for i, p in enumerate(prompts)]
    timing = {"exact": True}
    t0 = time.perf_counter(); stop = asyncio.Event(); eng_tel, gpu_tel = [], []

    async def one(s, i):
        body = {"model": model, "messages": [{"role": "user", "content": prompts[i]}], "max_tokens": sp["max_tokens"],
                "temperature": 0, "stream": True,
                "stream_options": {"include_usage": True, "continuous_usage_stats": True}}
        if think_kwarg:
            body["chat_template_kwargs"] = {think_kwarg: False}
        r_ = recs[i]; r_["start"] = time.perf_counter() - t0; chunks = 0
        async with s.post(base + "/v1/chat/completions", json=body, headers=api_key_hdr) as r:
            if r.status != 200:
                raise RuntimeError("HTTP %d from server: %s" % (r.status, (await r.text())[:300]))
            buf = b""
            async for data in r.content.iter_any():
                buf += data
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    line = line.strip()
                    if not line.startswith(b"data:") or line == b"data: [DONE]":
                        continue
                    ev = json.loads(line[5:])
                    t = time.perf_counter() - t0
                    u = ev.get("usage") or {}
                    ch = (ev.get("choices") or [{}])[0] if ev.get("choices") else {}
                    d = ch.get("delta") or {}
                    txt = (d.get("reasoning_content") or d.get("reasoning") or "") + (d.get("content") or "")
                    if u.get("prompt_tokens"):
                        r_["prompt_tokens"] = u["prompt_tokens"]
                        r_["cached_tokens"] = (u.get("prompt_tokens_details") or {}).get("cached_tokens")
                    if txt:
                        chunks += 1
                        if r_["ttft"] is None:
                            r_["ttft"] = t - r_["start"]
                        ct = u.get("completion_tokens")
                        if ct is None:
                            timing["exact"] = False; ct = chunks
                        r_["events"].append([round(t, 4), txt, ct])
                    if u.get("completion_tokens") is not None:
                        r_["completion_tokens"] = u["completion_tokens"]
        r_["end"] = time.perf_counter() - t0
        # usage_final: the token count came from the server, not from counting chunks. With it the server can tell
        # an engine that streams one token per chunk (llama.cpp) from a real estimate.
        r_["usage_final"] = r_.get("completion_tokens") is not None
        if r_.get("completion_tokens") is None:
            r_["completion_tokens"] = chunks
        if not timing["exact"] and chunks:  # rescale chunk counts to the server's final token count
            k = r_["completion_tokens"] / chunks
            for e in r_["events"]:
                e[2] = round(e[2] * k)

    async def tel(s):
        while not stop.is_set():
            t = round(time.perf_counter() - t0, 3)
            try:
                async with s.get(base + "/metrics") as r:
                    c = read_counters(await r.text(), engine)
                if c:
                    eng_tel.append([t] + c)
            except Exception:
                pass
            await asyncio.sleep(0.25)

    async def gpus():
        if gpu_local:
            await sample_gpus(stop, t0, gpu_tel)

    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=3600),
                                     connector=aiohttp.TCPConnector(limit=0)) as s:
        bg = [asyncio.create_task(tel(s)), asyncio.create_task(gpus())]
        await asyncio.sleep(1.0)
        await asyncio.gather(*(one(s, i) for i in range(sp["streams"])))
        await asyncio.sleep(1.0)
        stop.set()
        await asyncio.gather(*bg)
    return {"scene": scene, "streams": recs, "token_timing": "exact" if timing["exact"] else "chunk",
            "telemetry": {"engine": eng_tel, "engine_counters": engine, "gpu": gpu_tel}}


def api(path, key=None, body=None, raw=None, ctype="application/json"):
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    req = urllib.request.Request(API + path, data=data, method="POST" if data is not None else "GET",
                                 headers={"Content-Type": ctype, "User-Agent": "bmx/" + VERSION,
                                          **({"Authorization": "Bearer " + key} if key else {})})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        sys.exit("benchmaxxing.io said %d: %s" % (e.code, e.read().decode(errors="replace")[:600]))


def load_corpus(suite):
    cache = os.path.expanduser("~/.cache/bmx/%s-corpus.txt" % SUITE)
    if not os.path.exists(cache) or hashlib.sha256(open(cache, "rb").read()).hexdigest() != suite["corpus_sha256"]:
        os.makedirs(os.path.dirname(cache), exist_ok=True)
        print("downloading the suite corpus (%.1f MB) ..." % (suite["corpus_bytes"] / 1e6), file=sys.stderr)
        # name ourselves: the site's CDN refuses Python's default user agent (bmx 1.0.1 got HTTP 403 here)
        req = urllib.request.Request(API + suite["corpus_url"], headers={"User-Agent": "bmx/" + VERSION})
        with urllib.request.urlopen(req, timeout=120) as r, open(cache, "wb") as f:
            f.write(r.read())
        if hashlib.sha256(open(cache, "rb").read()).hexdigest() != suite["corpus_sha256"]:
            sys.exit("corpus checksum mismatch")
    return open(cache, encoding="utf-8").read()


def ensure_nofile(streams):
    """High-concurrency scenes (c512/c1024) open one socket per stream; raise the soft fd limit when possible."""
    need = streams + 256
    try:
        import resource
        soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
        if soft < need:
            target = need if hard == resource.RLIM_INFINITY else min(hard, max(4096, need))
            if target > soft:
                resource.setrlimit(resource.RLIMIT_NOFILE, (target, hard))
                soft = target
        if soft < streams + 64:
            print("note: open-file limit (%d) is below %d streams; raise it with `ulimit -n %d` if connections fail"
                  % (soft, streams, max(4096, need)), file=sys.stderr)
    except Exception:
        pass


def cmd_run(a):
    try:
        import aiohttp  # noqa: F401
    except ImportError:
        sys.exit("bmx needs aiohttp: pip install aiohttp")
    import asyncio
    base = a.base.rstrip("/")
    scenes = expand_scenes(a.scenes)
    bad = [s for s in scenes if s not in SCENES]
    if bad:
        sys.exit("unknown scene(s): %s (choose from %s, or presets: default, high, all)" % (",".join(bad), ",".join(SCENES)))
    ensure_nofile(max(SCENES[s]["streams"] for s in scenes))
    suite = api("/api/suite")
    if suite["version"] != SUITE:
        sys.exit("this bmx speaks %s, the server runs %s: download the current bmx.py" % (SUITE, suite["version"]))
    if suite.get("tool_version") and suite["tool_version"] != VERSION:
        print("note: bmx %s is available (this is %s). Update with: curl -O %s/bmx.py"
              % (suite["tool_version"], VERSION, API), file=sys.stderr)
    corpus = load_corpus(suite) if any("ctx_chars" in SCENES[s] for s in scenes) else None
    models = json.loads(get(base + "/v1/models"))["data"]
    model = a.model or models[0]["id"]
    eng = detect_engine(base)
    engine = {"name": a.engine or eng["name"] or "unknown", "version": a.engine_version or eng["version"],
              "counters": eng["name"], "command": a.command, "notes": a.notes}
    local = a.gpu_local if a.gpu_local is not None else bool(re.match(r"https?://(127\.|localhost|\[::1\])", base))
    system = detect_system() if local else {}
    if a.gpu_name:
        system["gpus"] = [{"name": a.gpu_name, "vram_gb": a.vram_gb} for _ in range(a.gpu_count or 1)]
    if a.cpu:
        system["cpu"] = a.cpu
    if not system.get("gpus") and not a.cpu:
        print("note: no local GPUs detected; pass --gpu-name/--gpu-count/--vram-gb to describe the server", file=sys.stderr)
    if a.key:
        ch = api("/api/challenge", key=a.key, body={"scenes": scenes})
        nonce, challenge = ch["nonce"], ch["id"]
    else:
        nonce, challenge = "local-" + secrets.token_hex(6), None
    hdr = {"Authorization": "Bearer " + a.server_key} if a.server_key else {}
    out = []
    for sc in scenes:
        print("%-8s %-30s" % (sc, SCENES[sc]["title"]), end=" ", flush=True, file=sys.stderr)
        r = asyncio.run(run_scene(base, model, sc, nonce, corpus, eng["name"], local, a.think_kwarg, hdr))
        gen = sum(x["completion_tokens"] for x in r["streams"])
        wall = max(x["end"] for x in r["streams"]) - min(x["start"] for x in r["streams"])
        print("%7.0f tok/s total  (%d tokens in %.1f s)" % (gen / wall, gen, wall), file=sys.stderr)
        out.append(r)
        time.sleep(a.gap)
    bundle = {"format": "bmx/1", "suite": SUITE, "tool": {"name": "bmx", "version": VERSION},
              "challenge": challenge, "nonce": nonce, "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
              "model": {"served_name": model, "hf_id": a.hf_id, "quant": a.quant, "revision": a.revision},
              "engine": engine, "system": system, "gpu_local": local, "think_kwarg": a.think_kwarg, "scenes": out}
    path = a.out or "run-%s.bmx.gz" % time.strftime("%Y%m%d-%H%M%S")
    with gzip.open(path, "wt", encoding="utf-8") as f:
        json.dump(bundle, f, separators=(",", ":"))
    print("wrote %s (%.1f MB)" % (path, os.path.getsize(path) / 1e6), file=sys.stderr)
    if a.submit:
        submit(path, a.key)


def submit(path, key):
    if not key:
        sys.exit("submitting needs a key: get one at %s/submit" % API)
    r = api("/api/runs", key=key, raw=open(path, "rb").read(), ctype="application/gzip")
    print("run %s: %s\n%s/run/%s" % (r["id"], r["status"], API, r["id"]))
    for c in r.get("checks", []):
        if not c["ok"]:
            print("  check failed: %s (%s)" % (c["name"], c["detail"]))


def main():
    ap = argparse.ArgumentParser(prog="bmx", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="run the suite against an endpoint")
    r.add_argument("--base", required=True, help="server root, e.g. http://127.0.0.1:8000 (no /v1)")
    r.add_argument("--model", help="served model name (default: the first in /v1/models)")
    r.add_argument("--hf-id", help="Hugging Face repo of the weights, e.g. deepseek-ai/DeepSeek-V4.1-Flash-1017")
    r.add_argument("--quant", help="weight format, e.g. FP8, NVFP4, MXFP4, Q4_K_M")
    r.add_argument("--revision", help="weights revision or package name")
    r.add_argument("--engine", help="engine name if not detected (vllm, sglang, llama.cpp, flare, ...)")
    r.add_argument("--engine-version")
    r.add_argument("--command", help="the command that started the server (shown on the run page)")
    r.add_argument("--notes", help="free text shown on the run page")
    r.add_argument("--gpu-name"); r.add_argument("--gpu-count", type=int); r.add_argument("--vram-gb", type=int)
    r.add_argument("--cpu")
    r.add_argument("--gpu-local", type=lambda s: s.lower() in ("1", "true", "yes"), default=None,
                   help="sample local GPU power: nvidia-smi, or AMD/Intel through sysfs (default: when --base is localhost)")
    r.add_argument("--scenes", default=DEFAULT_SCENES,
                   help="comma-separated scenes or presets: default (c1..c64+ctx), high (c1..c1024), all")
    r.add_argument("--think-kwarg", default="enable_thinking",
                   help="chat_template_kwargs key that turns thinking off ('' to send none)")
    r.add_argument("--server-key", help="API key for your inference server, if it needs one")
    r.add_argument("--gap", type=float, default=3.0, help="seconds of quiet between scenes")
    r.add_argument("--key", default=os.environ.get("BMX_KEY"), help="your benchmaxxing.io key (or BMX_KEY)")
    r.add_argument("--out"); r.add_argument("--submit", action="store_true")
    s = sub.add_parser("submit", help="submit a bundle")
    s.add_argument("path"); s.add_argument("--key", default=os.environ.get("BMX_KEY"))
    a = ap.parse_args()
    if a.cmd == "run":
        if a.submit and not a.hf_id:
            sys.exit("--submit needs --hf-id so the run lands on the right model's board")
        cmd_run(a)
    else:
        submit(a.path, a.key)


if __name__ == "__main__":
    main()
