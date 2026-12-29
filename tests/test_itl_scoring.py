"""Client-observed token spacing comes from original events, before replay coalescing."""
import pytest

from benchmaxxing import scoring


def stream(ticks):
    events = [[tick / 10_000, "x", count] for count, tick in enumerate(ticks, 1)]
    return {"events": events, "completion_tokens": len(events), "usage_final": True}


def scene(*streams):
    return {"token_timing": "exact", "streams": list(streams)}


def test_nearest_rank_pools_within_stream_gaps_without_first_token_or_end_waits():
    # 100 gaps of 0.1, 0.2, ... 10.0 ms. Different stream lengths and widely separated starts
    # distinguish a pooled percentile from a mean of percentiles or gaps spanning sessions.
    a = stream([100_000 + n * (n + 1) // 2 for n in range(96)])
    b = stream([900_000 + n * (n + 1) // 2 for n in range(95, 101)])
    a.update(start=0, end=70, ttft=10)
    b.update(start=0, end=120, ttft=90.456)
    assert scoring.inter_token_metrics(scene(a, b)) == {
        "itl_intervals": 100, "itl_p95_ms": 9.5, "itl_p99_ms": 9.9,
    }


def test_same_tick_deliveries_count_even_when_a_replay_would_merge_them():
    s = stream([10_000] * 96 + [10_001, 10_002, 10_003, 10_004, 10_005])
    assert scoring.inter_token_metrics(scene(s)) == {
        "itl_intervals": 100, "itl_p95_ms": 0.0, "itl_p99_ms": 0.1,
    }


def test_single_token_stream_adds_no_gap_and_legacy_exact_counts_are_usable():
    legacy = stream([9_997, 10_000, 10_013])
    del legacy["usage_final"]
    assert scoring.inter_token_metrics(scene(legacy, stream([30_000]))) == {
        "itl_intervals": 2, "itl_p95_ms": 1.3, "itl_p99_ms": 1.3,
    }


@pytest.mark.parametrize("mode", [None, "chunk", "one per chunk"])
def test_estimated_or_rescaled_counters_do_not_prove_token_timing(mode):
    s = scene(stream([10, 11, 12]))
    s["token_timing"] = mode
    assert scoring.inter_token_metrics(s) == {}


@pytest.mark.parametrize("bad", [
    {"completion_tokens": 4},  # one untimed final token
    {"completion_tokens": 2},
    {"usage_final": False},
    {"events": [[0, "x", 1], [0.1, "x", 3], [0.3, "x", 3]]},
    {"events": [[0, "x", 0], [0.1, "x", 2], [0.3, "x", 3]]},
    {"events": [[0, "x", True], [0.1, "x", 2], [0.3, "x", 3]]},
    {"events": [[0, "x", 1], [0.1, "x", 2], [0.3, "x", 4]]},
    {"events": [[0, "x", 1], [0.1, "x", 2], [0.09999, "x", 3]]},
    {"events": [[0, "x", 1], [0.1, "x", 2], [0.3]]},
    {"events": []},
    {"events": None},
])
def test_one_unreliable_stream_disqualifies_the_whole_scene(bad):
    suspect = stream([100, 200, 300])
    suspect.update(bad)
    assert scoring.inter_token_metrics(scene(stream([10, 11]), suspect)) == {}


@pytest.mark.parametrize("t", [None, True, -1, "0", float("nan"), float("inf"), 1e308, 10**500])
def test_malformed_timestamp_never_generates_a_latency(t):
    s = stream([0, 1])
    s["events"][-1][0] = t
    assert scoring.inter_token_metrics(scene(s)) == {}


@pytest.mark.parametrize("sc", [None, {}, scene(), scene(None), scene(stream([])), scene(stream([1]))])
def test_no_intervals_means_no_metrics(sc):
    assert scoring.inter_token_metrics(sc) == {}
