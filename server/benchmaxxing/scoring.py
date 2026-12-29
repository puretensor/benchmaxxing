"""Metrics and checks. The rules, numbers, names and wording here are the scoring contract: changing any of them changes
what a stored run means, so a change needs a rescore (app.py rescore) and a version bump."""
import json
import math
import re
import statistics
import time

from . import suite as su

bmx = su.bmx

HANDLE = re.compile(r"^[a-z0-9][a-z0-9_-]{2,23}$")
HF_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,95}/[A-Za-z0-9][A-Za-z0-9._-]{0,95}$")
RUN_ID = re.compile(r"[A-Za-z0-9]{1,32}")

COLD_TEMPLATE_TOKENS = 32  # chat-template tokens ahead of the prompt that a prefix cache may share across streams
PAIRED_MAX = 0.02  # share of a scene's tokens that may arrive two to a chunk for "one per chunk" timing
CHALLENGE_TTL_S = 12 * 3600
SCENE_CHECKS = [  # the checks of one scene, in the order check_bundle appends them: (suffix, short label)
    ("all agents sent together", "Sent together"),
    ("agents ran concurrently", "Ran together"),
    ("prompts were cold", "Cold prompts"),
    ("outputs are distinct", "Distinct outputs"),
    ("characters per token plausible", "Characters per token"),
    ("per-agent speed plausible", "Agent speed"),
    ("token timing from the server", "Token timing"),
]


def valid_id(s):
    """A run id is letters and digits only. Anything else never reaches the database or the filesystem."""
    return isinstance(s, str) and RUN_ID.fullmatch(s) is not None


def clean(s, n=200):
    if s is None:
        return None
    s = re.sub(r"[\x00-\x08\x0b-\x1f\x7f\ud800-\udfff]", "", str(s)).strip()   # control characters and lone surrogates
    return s[:n] or None


def number_or_none(v):
    """A finite number, or None. Submitter-supplied numbers are stored only when they are real numbers."""
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None


def gpu_short(name):
    # "NVIDIA RTX PRO 6000 ..." -> "RTX PRO 6000 ...", "AMD Radeon AI PRO R9700" -> "Radeon AI PRO R9700",
    # "Intel(R) Arc(TM) B580 Graphics" -> "Arc B580 Graphics"
    name = re.sub(r"\((R|TM)\)", "", name or "")
    name = re.sub(r"\s+", " ", name).strip()
    short = re.sub(r"^(NVIDIA|AMD|Intel) ", "", name)
    return name if short.startswith("GPU ") else short  # keep the vendor on a bare "AMD GPU 0x1586"


def timing_mode(sc):
    """('exact' | 'one per chunk' | 'chunk', tokens that arrived paired, total tokens).
    'exact': the server reported a running token count with every chunk.
    'one per chunk': it did not (llama.cpp), but the server's own final count shows chunks carried one token each,
    apart from at most PAIRED_MAX of tokens that came two to a chunk (held back to finish a multi-byte character, for
    example). Chunk times are then token times to within one chunk. The headline numbers never depend on this: they use
    the server's token count and the stream timestamps.
    'chunk': token times are an estimate."""
    st = sc.get("streams") or []
    total = sum(s.get("completion_tokens") or 0 for s in st)
    if sc.get("token_timing") == "exact":
        return "exact", 0, total

    def from_server(s):  # bmx >= 1.0.2 says so; older bundles: usage arrived iff prompt_tokens was set
        return s["usage_final"] if "usage_final" in s else bool(s.get("prompt_tokens"))
    paired = sum((s.get("completion_tokens") or 0) - len(s.get("events") or []) for s in st)
    if st and total and all(from_server(s) and 0.95 * s["completion_tokens"] <= len(s.get("events") or []) <= s["completion_tokens"]
                            for s in st) and paired <= PAIRED_MAX * total:
        return "one per chunk", paired, total
    return "chunk", paired, total


def inter_token_metrics(sc):
    """Pool gaps between consecutive tokens in each stream of an original bundle.

    Client timestamps have 0.1 ms resolution. Keep simultaneous arrivals, but exclude
    first-token waits. Rescaled chunk counts and merged replays cannot establish these
    gaps. Even an exact stream may have multi-token events or an untimed final token.
    In those cases omit the whole scene so a subset cannot bias the percentiles.
    """
    if not isinstance(sc, dict) or sc.get("token_timing") != "exact":
        return {}
    streams = sc.get("streams")
    if not isinstance(streams, (list, tuple)):
        return {}
    gaps = []
    for s in streams:
        # Exact bundles pre-dating usage_final already have per-event server counts.
        if not isinstance(s, dict) or s.get("usage_final", True) is not True:
            return {}
        events, total = s.get("events"), s.get("completion_tokens")
        if not isinstance(events, (list, tuple)) or type(total) is not int or total < 1 or len(events) != total:
            return {}
        last_time, last_tick = 0, None
        for count, event in enumerate(events, 1):
            if not isinstance(event, (list, tuple)) or len(event) != 3:
                return {}
            t, text, n = event
            if type(n) is not int or n != count or not isinstance(text, str) or type(t) not in (float, int) or t < last_time:
                return {}
            try:
                tick = round(float(t) * 10_000)
            except (ValueError, OverflowError):  # non-finite or outside the clock's range
                return {}
            if last_tick is not None:
                gaps.append(tick - last_tick)
            last_time, last_tick = t, tick
    if not gaps:
        return {}
    gaps.sort()

    def percentile(p):
        # Nearest rank, converted from a 1-based rank to a 0-based index.
        return gaps[(p * len(gaps) - 1) // 100] / 10

    return {"itl_p95_ms": percentile(95), "itl_p99_ms": percentile(99), "itl_intervals": len(gaps)}


def cold_allowance(scene, nonce, prompt_tokens):
    """Cached prompt tokens a stream may report and still count as cold: the chat template plus the run tag every
    stream of the scene shares (at most one token per character), or 2% of a long prompt."""
    return max(COLD_TEMPLATE_TOKENS + len(bmx.shared_head(scene, nonce)), 0.02 * prompt_tokens)


def scene_metrics(sc, spec):
    st = sc["streams"]
    t0 = min(s["start"] for s in st)
    t1 = max(s["end"] for s in st)
    wall = t1 - t0
    gen = sum(s["completion_tokens"] for s in st)
    per = []
    for s in st:
        dt = s["end"] - s["start"] - s["ttft"]
        if dt > 0 and s["completion_tokens"] > 1:
            per.append((s["completion_tokens"] - 1) / dt)
    ttfts = sorted(s["ttft"] for s in st)
    prompt = sum(s.get("prompt_tokens") or 0 for s in st)
    tel = sc.get("telemetry") or {}
    eng = tel.get("engine") or []
    peak_prefill, source = 0.0, "estimate"
    for i, a in enumerate(eng):
        for b in eng[i + 1:]:
            if b[0] - a[0] >= 1.0:
                peak_prefill = max(peak_prefill, (b[2] - a[2]) / (b[0] - a[0])); source = "engine counter"; break
    if source == "estimate":
        peak_prefill = prompt / max(ttfts[-1], 1e-3)
    m = {"agents": len(st), "generated": gen, "prompt_tokens": prompt, "wall_s": round(wall, 3),
         "agg_tps": round(gen / wall, 1) if wall > 0 else 0, "per_agent_tps": round(statistics.median(per), 1) if per else 0,
         "ttft_median_s": round(statistics.median(ttfts), 4), "ttft_p90_s": round(ttfts[int(0.9 * (len(ttfts) - 1))], 4),
         "ttft_max_s": round(ttfts[-1], 4), "peak_prefill_tps": round(peak_prefill), "prefill_source": source,
         "token_timing": timing_mode(sc)[0]}
    gpu = tel.get("gpu") or []
    burst = [g for g in gpu if t0 <= g[0] <= t1]
    if len(burst) >= 4 and wall >= 5.0:  # nvidia-smi averages power over ~1 s, so short scenes under-read
        joules = 0.0
        for a, b in zip(burst, burst[1:]):
            joules += (sum(a[1]) + sum(b[1])) / 2 * (b[0] - a[0])
        span = burst[-1][0] - burst[0][0]
        if span > 0.5 and joules > 0:
            joules *= wall / span  # extend to the whole burst
            m["avg_power_w"] = round(joules / wall)
            m["tok_per_joule"] = round(gen / joules, 3)
    return m


def check_bundle(b, user, ch, suite, rescore=False, now=None):
    """Returns (hard_errors, checks). A hard error rejects the bundle; a failed check flags the run.
    `ch` is the challenge row the bundle names (or None). rescore=True re-checks a stored bundle: the challenge must
    still be the owner's and match the nonce, but it is allowed to be used and old."""
    hard, checks = [], []
    now = time.time() if now is None else now

    def chk(name, ok, detail=""):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})

    if b.get("format") != "bmx/1":
        return ["unknown bundle format"], checks
    if b.get("suite") != bmx.SUITE:
        return ["suite %r is not %s; download the current bmx.py" % (b.get("suite"), bmx.SUITE)], checks
    hf = ((b.get("model") or {}).get("hf_id") or "")
    if not HF_ID.match(hf):
        hard.append("model.hf_id must be a Hugging Face repo id like org/name")
    if not ch or ch["user_id"] != user["id"]:
        hard.append("challenge missing or not yours: run bmx with --key so it fetches one")
    elif ch["used"] and not rescore:
        hard.append("challenge already used: each run needs a fresh one")
    elif now - ch["created"] > CHALLENGE_TTL_S and not rescore:
        hard.append("challenge expired (runs must be submitted within 12 hours)")
    elif ch["nonce"] != b.get("nonce"):
        hard.append("nonce does not match the challenge")
    scenes = b.get("scenes") or []
    names = [s.get("scene") for s in scenes]
    if not scenes or len(set(names)) != len(names) or any(n not in bmx.SCENES for n in names):
        hard.append("scenes must be distinct members of %s" % ",".join(bmx.SCENES))
    if hard:
        return hard, checks
    allowed = set(json.loads(ch["scenes"] or "[]"))
    if allowed and not set(names) <= allowed:
        hard.append("scenes differ from the ones the challenge was issued for")
    for sc in scenes:
        n, spec = sc["scene"], bmx.SCENES[sc["scene"]]
        st = sc.get("streams") or []
        if len(st) != spec["streams"]:
            hard.append("%s: expected %d streams, got %d" % (n, spec["streams"], len(st))); continue
        for i, s in enumerate(sorted(st, key=lambda x: x.get("i", 0))):
            want = bmx.sha(bmx.build_prompt(n, i, b["nonce"], suite.corpus()))
            if s.get("prompt_sha256") != want:
                hard.append("%s stream %d: prompt is not the suite prompt" % (n, i)); break
            ev = s.get("events") or []
            ct = s.get("completion_tokens")
            if not ev or not isinstance(ct, int) or ct < 1:
                hard.append("%s stream %d: no output" % (n, i)); break
            if ct > spec["max_tokens"] + 4:
                hard.append("%s stream %d: %d tokens exceeds the cap of %d" % (n, i, ct, spec["max_tokens"])); break
            if s.get("ttft") is None or not (0 <= s["start"] <= ev[0][0] <= s["end"]):
                hard.append("%s stream %d: timestamps out of order" % (n, i)); break
            for a_, b_ in zip(ev, ev[1:]):
                if b_[0] < a_[0] or b_[2] < a_[2]:
                    hard.append("%s stream %d: events not monotonic" % (n, i)); break
        if hard:
            continue
        starts = [s["start"] for s in st]
        chk("%s: all agents sent together" % n, max(starts) - min(starts) <= 2.0,
            "spread %.2f s" % (max(starts) - min(starts)))
        if len(st) > 1:
            first_end = min(s["end"] for s in st) - 0.01
            active = sum(1 for s in st if s["start"] <= first_end <= s["end"])
            chk("%s: agents ran concurrently" % n, active >= 0.9 * len(st), "%d of %d running at once" % (active, len(st)))
        cached = [(s.get("cached_tokens") or 0, s.get("prompt_tokens") or 0) for s in st]
        warm = [c_ for c_, p_ in cached if c_ > cold_allowance(n, b["nonce"], p_)]
        hits = sum(1 for c_, _ in cached if c_)
        chk("%s: prompts were cold" % n, not warm,
            "%d of %d streams report cached prompt tokens beyond the shared template and run tag" % (len(warm), len(st))
            if warm else ("no cached prompt tokens" if not hits else
                          "%d of %d streams reused only the shared template and run tag (at most %d tokens)"
                          % (hits, len(st), max(c_ for c_, _ in cached))))
        texts = ["".join(e[1] for e in s["events"]) for s in st]
        chk("%s: outputs are distinct" % n, len(set(texts)) >= 0.8 * len(texts), "%d distinct of %d" % (len(set(texts)), len(texts)))
        ratio = sum(len(t) for t in texts) / max(1, sum(s["completion_tokens"] for s in st))
        chk("%s: characters per token plausible" % n, 1.2 <= ratio <= 12, "%.2f chars/token" % ratio)
        m = scene_metrics(sc, spec)
        chk("%s: per-agent speed plausible" % n, m["per_agent_tps"] <= 4000, "%.0f tok/s" % m["per_agent_tps"])
        tm, paired, total = timing_mode(sc)
        chk("%s: token timing from the server" % n, tm != "chunk",
            "exact per-chunk counts" if tm == "exact" else
            ("one token per chunk, checked against the server's own token count" if not paired else
             "one token per chunk, checked against the server's own token count (%d of %d tokens arrived two to a chunk)"
             % (paired, total)) if tm == "one per chunk" else "estimated from chunk count")
    return hard, checks


def _finite(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


BUNDLE_KEYS = frozenset(("format", "suite", "tool", "challenge", "nonce", "created", "model", "engine", "system",
                         "gpu_local", "think_kwarg", "scenes"))


def shape_problems(b):
    """Reasons a bundle that passed check_bundle is still not storable: every number the stored metrics and the replay
    are built from must be a finite number, and every event a [time, text, count] triple. Returns a list of reasons."""
    out = []
    extra = sorted(str(k)[:40] for k in b if k not in BUNDLE_KEYS)
    if extra:
        out.append("unknown top-level field%s: %s" % ("s" if len(extra) > 1 else "", ", ".join(extra[:5])))
    for sc in b["scenes"]:
        n = sc["scene"]
        for i, s in enumerate(sc["streams"]):
            if not all(_finite(s.get(k)) for k in ("start", "end", "ttft", "completion_tokens")):
                out.append("%s stream %d: start, end, ttft and completion_tokens must be finite numbers" % (n, i)); break
            if not all(isinstance(e, (list, tuple)) and len(e) >= 3 and _finite(e[0]) and isinstance(e[1], str)
                       and _finite(e[2]) for e in s["events"]):
                out.append("%s stream %d: events must be [time, text, count] with finite numbers" % (n, i)); break
            for k in ("prompt_tokens", "cached_tokens"):
                if s.get(k) is not None and not _finite(s[k]):
                    out.append("%s stream %d: %s must be a number" % (n, i, k)); break
        tel = sc.get("telemetry") or {}
        if not isinstance(tel, dict):
            out.append("%s: telemetry must be an object" % n); continue
        for k in ("engine", "gpu"):
            rows = tel.get(k) or []
            ok = isinstance(rows, list) and all(isinstance(r, (list, tuple)) and len(r) >= 3 and _finite(r[0]) for r in rows)
            if ok and k == "engine":
                ok = all(_finite(r[1]) and _finite(r[2]) for r in rows)
            if ok and k == "gpu":
                ok = all(isinstance(r[1], (list, tuple)) and all(_finite(w) for w in r[1]) for r in rows)
            if not ok:
                out.append("%s: telemetry.%s rows must be [time, ...] with finite numbers" % (n, k))
    return out


def finite_metrics(m):
    return all(not isinstance(v, float) or math.isfinite(v) for v in m.values())


def replay(sc):
    """Compact replay for the site: re-based times, merged same-instant events."""
    st = sc["streams"]
    t0 = min(s["start"] for s in st)
    out = []
    for s in sorted(st, key=lambda x: x.get("i", 0)):
        ev = []
        for t, txt, c in s["events"]:
            t = round(t - t0, 3)
            if ev and ev[-1][0] == t:
                ev[-1][1] += txt; ev[-1][2] = c
            else:
                ev.append([t, txt, c])
        out.append({"label": clean(s.get("label"), 80), "prompt": s.get("prompt_tokens") or 0,
                    "cached": s.get("cached_tokens") or 0, "start": round(s["start"] - t0, 3),
                    "ttft": round(s["ttft"], 3), "end": round(s["end"] - t0, 3), "tokens": s["completion_tokens"], "ev": ev})
    tel = sc.get("telemetry") or {}
    eng = [[round(r[0] - t0, 3), r[1], r[2]] for r in tel.get("engine") or []]
    gpu = [[round(r[0] - t0, 3), r[1], r[2]] for r in tel.get("gpu") or []]
    return {"streams": out, "tel": eng, "gpu": gpu}
