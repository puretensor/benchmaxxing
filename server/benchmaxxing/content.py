"""Facts the Method and Submit pages state, kept as data so the pages and the server cannot drift apart. The wording is
the site's existing wording; limits are read from the live settings where the server enforces them."""

ISSUES_URL = "https://github.com/puretensor/benchmaxxing/issues"
REPO_URL = "https://github.com/puretensor/benchmaxxing"

METHOD_INTRO = ("The server rebuilds the prompts from a one-time challenge, checks the run and computes the scores from "
                "the token trace.")

SUITE_TEXT = {
    "intro": ("Each scene sends all of its requests at the same moment and waits for the last one to finish. Each scene is "
              "its own board. Every prompt opens with a line carrying the run's one-time challenge, the scene and the "
              "agent number, so no two prompts share a prefix, across agents or across runs."),
    "coding": {"title": "Coding scenes (c1 to c64)",
               "text": ("Sixteen engineering problems (an LRU cache with TTL, a token-bucket limiter, an RFC 4180 CSV parser, "
                        "an interval tree, a cron parser and more), each in Python, Rust, Go and TypeScript, so up to 64 "
                        "different tasks. The output cap is 1,100 tokens and nearly every agent writes all of it.")},
    "high": {"title": "High-concurrency scenes (c128 to c1024, optional)",
             "text": ("For DP/EP and high-batch engines that scale past 64 slots, optional scenes c128, c256, c512 and c1024 "
                      "pair the 64 base tasks with 16 engineering variants (1,024 distinct cold prompts) and scaled output caps "
                      "(550, 300, 180 and 120 tokens) so a full run stays compact while sustaining a 5+ second burst for power "
                      "integration. Run them with bmx.py --scenes high or --scenes all.")},
    "context": {"title": "Context scenes (ctx32k, ctx128k)",
                "text": ("Code reviews over slices of a fixed corpus: 2.4 MB of the CPython 3.12 standard library (PSF "
                         "licence), downloadable and hash-checked. The slices are fixed in characters, so every model reads "
                         "the same text. Token counts differ by tokenizer and are reported as each model counted them.")},
    "sampling": {"title": "Sampling",
                 "text": "Temperature 0, thinking off, streamed. Engines that floor temperature above zero say so in their notes."},
}

METRICS = [
    {"id": "agg_tps", "name": "Total",
     "text": ("Every token written in the scene, divided by the time from the first request leaving to the last one "
              "finishing. The capacity figure for serving.")},
    {"id": "per_agent_tps", "name": "Each agent",
     "text": ("For each agent, tokens after the first divided by the time from its first token to its last; the median "
              "across agents. What one user of a busy server feels.")},
    {"id": "ttft_median_s", "name": "First token",
     "text": ("From sending a request to its first token, median and 90th percentile across agents. On context scenes "
              "this is mostly reading time.")},
    {"id": "itl", "name": "Inter-token latency (P95 and P99)",
     "text": ("At least 95% of the gaps between tokens are no longer than the P95 value. P99 covers 99%. "
              "We pool consecutive gaps within each session across the workload and use the nearest rank. "
              "We exclude the wait for the first token. The client records arrivals to 0.1 ms, so tokens delivered "
              "together can have zero gap. We include those zeros. A result requires one timestamp per token "
              "in every session, confirmed by the server’s token counts.")},
    {"id": "peak_prefill_tps", "name": "Input read",
     "text": ("The fastest one-second rise of the engine's prompt-token counter during the scene, sampled every 250 ms "
              "(vLLM, SGLang, llama.cpp and Flare expose one). Without a counter: prompt tokens over the slowest first "
              "token, marked as an estimate.")},
    {"id": "tok_per_joule", "name": "Per joule",
     "text": ("Tokens written per joule of GPU energy. Power is sampled on the GPU host every 250 ms and integrated over "
              "the scene: nvidia-smi on NVIDIA cards, the kernel's hwmon power readings on AMD cards, and the hwmon energy "
              "counter on Intel Arc cards, with no vendor tool needed for either. Shown only for scenes of 5 seconds or "
              "more, because the drivers average power over about a second.")},
]

CHECKS_INTRO = ("Hard checks reject a bundle. Soft checks decide between verified and flagged. A flagged run still lists, "
                "with the reason on its page.")

HARD_CHECKS = [
    {"id": "challenge", "name": "One-time challenge",
     "text": ("Each run starts by fetching a challenge tied to your key. The bundle must carry it, unused and less than "
              "12 hours old.")},
    {"id": "prompts", "name": "Exact suite prompts",
     "text": ("The server rebuilds every prompt from the suite, the challenge and the corpus, and compares hashes with the "
              "bundle. A changed prompt, task or context slice is rejected.")},
    {"id": "traces", "name": "Well-formed traces",
     "text": ("The right number of agents per scene, timestamps and token counts that only go up, output inside each "
              "scene's cap.")},
]

# One entry per check a scene gets. `key` is the suffix of the stored check name ("c64: all agents sent together").
SOFT_CHECKS = [
    {"key": "all agents sent together", "id": "sent-together", "name": "Sent together", "short": "Sent together",
     "text": "all agents in a scene started within 2 seconds of each other."},
    {"key": "agents ran concurrently", "id": "ran-together", "name": "Ran together", "short": "Ran together",
     "text": "when the first agent finished, at least 90% were still running.", "multi_agent_only": True},
    {"key": "prompts were cold", "id": "cold", "name": "Cold", "short": "Cold prompts",
     "text": ("the server reported no meaningful prefix-cache hits. A cache may reuse only what every stream shares: the "
              "chat template and the run tag that opens each prompt (32 tokens plus the tag), or 2% of a long prompt.")},
    {"key": "outputs are distinct", "id": "distinct", "name": "Distinct", "short": "Distinct outputs",
     "text": "at least 80% of outputs in a scene differ from each other."},
    {"key": "characters per token plausible", "id": "plausible-chars", "name": "Plausible",
     "short": "Characters per token", "text": "1.2 to 12 characters per token."},
    {"key": "per-agent speed plausible", "id": "plausible-speed", "name": "Plausible speed", "short": "Agent speed",
     "text": "median agent speed at most 4,000 tok/s."},
    {"key": "token timing from the server", "id": "exact-timing", "name": "Exact timing", "short": "Token timing",
     "text": ("the server sent a running token count with every chunk, or (llama.cpp) its own final count shows each chunk "
              "carried one token, with at most 2% of tokens arriving two to a chunk. Headline numbers never depend on this; "
              "they use the server's token count and the stream timestamps.")},
]

CANNOT = ("Nothing run on your own hardware can be proven from the outside. A determined faker could write a bundle by "
          "hand. What we can do is make faking expensive and visible: every run publishes its full trace, so its output, "
          "timing and pacing are open to anyone, and odd ones are easy to spot. We hide runs that turn out false, and "
          "disable keys that submit them.")

ENGINES = [  # value of --engine (empty: let the tool detect it), label
    {"id": "", "label": "Detect it"}, {"id": "vllm", "label": "vLLM"}, {"id": "sglang", "label": "SGLang"},
    {"id": "llama.cpp", "label": "llama.cpp"}, {"id": "trtllm", "label": "TensorRT-LLM"}, {"id": "flare", "label": "Flare"},
    {"id": "ember", "label": "Ember"},
]

SUBMIT_INTRO = ("Any OpenAI-compatible streaming server works: vLLM, SGLang, llama.cpp, TensorRT-LLM, Flare, your own. "
                "The full suite takes a few minutes on a fast box. Allow longer on small hardware, and skip scenes your "
                "model's context window can't hold.")

SUBMIT_STEPS = [
    {"n": 1, "id": "key", "title": "Get a key",
     "text": ("Pick a public handle. It shows on every run you submit. Contact is optional and never shown; we only use it "
              "if something about a run needs a word.")},
    {"n": 2, "id": "tool", "title": "Get the tool",
     "text": "One Python file, MIT licensed. It needs Python 3.9+ and aiohttp."},
    {"n": 3, "id": "run", "title": "Run and submit",
     "text": ("Point it at your server's root (no /v1). Run on the machine with the GPUs if you can, so GPU power is "
              "recorded too. On a remote endpoint, describe the hardware with flags.")},
    {"n": 4, "id": "watch", "title": "Watch it",
     "text": ("The tool prints your run's page. The server checks the bundle, computes every number and puts each scene on "
              "its board. A run that fails a check still lists, marked flagged with the reason.")},
]

CLEAN_RUN_NOTES = [
    {"title": "Keep the server quiet",
     "text": "Other traffic during a run makes your numbers worse, and the timing shows it."},
    {"title": "Exact token timing",
     "text": ("The tool asks for per-chunk token counts (stream_options.continuous_usage_stats). vLLM, SGLang and Flare send "
              "them. llama.cpp streams one token per chunk instead, which the server confirms against its own final count. "
              "Where neither holds, timing is estimated from chunk counts and the run says so.")},
    {"title": "Thinking off",
     "text": ("The tool sends chat_template_kwargs: {\"enable_thinking\": false}. Use --think-kwarg thinking if your template "
              "uses another key, or --think-kwarg '' to send none.")},
    {"title": "Prefix caching can stay on",
     "text": ("Every prompt opens with a run tag, so a cache can reuse only the chat template and that tag, which the check "
              "for cold prompts allows for and which cannot help your numbers.")},
]

API_EXAMPLES = ["GET /api/suite", "/api/board?scene=c64", "/api/runs/<id>", "/api/runs/<id>/trace/<scene>",
                "/api/runs/<id>/bundle"]
