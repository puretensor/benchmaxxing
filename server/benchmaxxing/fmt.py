"""Number and date formatting shared by the views, the page meta and the template filters. Plain text out, no markup."""
import re
import time

# key -> (label, unit, digits, higher is better or None when "better" has no meaning)
METRIC_FORMATS = {
    "agg_tps": ("Total", "tok/s", 1, True),
    "per_agent_tps": ("Each agent", "tok/s", 1, True),
    "ttft_median_s": ("First token, median", "s", 2, False),
    "ttft_p90_s": ("First token, 90th percentile", "s", 2, False),
    "itl_p95_ms": ("Inter-token P95", "ms", 1, False),
    "itl_p99_ms": ("Inter-token P99", "ms", 1, False),
    "ttft_max_s": ("First token, slowest", "s", 2, False),
    "peak_prefill_tps": ("Input read", "tok/s", 0, True),
    "tok_per_joule": ("Per joule", "tok/J", 2, True),
    "avg_power_w": ("Average power", "W", 0, None),
    "wall_s": ("Scene time", "s", 1, None),
    "generated": ("Tokens written", "tokens", 0, None),
    "prompt_tokens": ("Prompt tokens", "tokens", 0, None),
    "agents": ("Agents", "", 0, None),
}


def num(v, digits=0):
    """1234.5 -> '1,234.5' with a fixed number of decimals; None -> an en dash."""
    if v is None:
        return "\u2013"
    return f"{v:,.{digits}f}"


def metric(key, v):
    """A metric value as shown in a table cell, without its unit."""
    if v is None:
        return "\u2013"
    digits = METRIC_FORMATS.get(key, ("", "", 1, None))[2]
    if key.startswith("ttft") and v >= 10:
        digits = 1
    return num(v, digits)


def display_value(key, v):
    """The value rounded the way it is printed in a table cell (first-token times: whole milliseconds under a second,
    then two or one decimals of seconds). Two values that print the same are equal for ranking purposes."""
    if v is None:
        return None
    if key.startswith("ttft"):
        return round(v * 1000) / 1000 if v < 1 else round(v, 1 if v >= 10 else 2)
    return round(v, METRIC_FORMATS.get(key, ("", "", 1, None))[2])


def metric_with_unit(key, v):
    unit = METRIC_FORMATS.get(key, ("", "", 0, None))[1]
    return metric(key, v) + ((" " + unit) if unit and v is not None else "")


def iso(ts):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts)) if ts else None


def date(ts):
    return time.strftime("%Y-%m-%d", time.gmtime(ts)) if ts else None


def ago(ts, now=None):
    """'3 minutes ago', '2 days ago', or the date for anything older than 60 days."""
    if not ts:
        return ""
    s = max(0, (time.time() if now is None else now) - ts)
    for limit, unit, div in ((60, "second", 1), (3600, "minute", 60), (86400, "hour", 3600), (86400 * 60, "day", 86400)):
        if s < limit:
            n = max(1, int(s // div))
            return "%d %s%s ago" % (n, unit, "" if n == 1 else "s")
    return date(ts)


def hardware(count, gpu_name, raw):
    """(display, full) names for the hardware of a setup. Full is '4\u00d7 RTX PRO 6000 Blackwell Max-Q Workstation Edition' (the
    multiplication sign, never an x); display drops ' Workstation Edition' and keeps Max-Q and Server Edition."""
    if count and gpu_name:
        full = "%d\u00d7 %s" % (count, gpu_name)
    else:
        full = re.sub(r"^(\d+)\s*[x\u00d7]\s+", "\\1\u00d7 ", (raw or "").strip())
    return re.sub(r"\s*Workstation Edition\b", "", full).strip(), full


def gpu_display(name):
    """A GPU name as shown in a filter list: the same shortening, no count."""
    return re.sub(r"\s*Workstation Edition\b", "", name or "").strip()


def short_value(key, v):
    """A value as people write it at the end of a small chart line: 5,037 and 83.5 tok/s, 190 ms and 4.6 s."""
    if v is None:
        return "\u2013"
    if key.startswith("ttft"):
        return "%s ms" % num(round(v * 1000)) if v < 1 else "%s s" % num(v, 1 if v >= 10 else 2)
    if key == "tok_per_joule":
        return num(v, 2)
    return num(v, 0 if v >= 100 else 1)
