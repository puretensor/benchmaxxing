"""The disabled Play button (secondary on hairline) must meet WCAG AA 4.5:1 in every theme."""
import pathlib, re

CSS = pathlib.Path(__file__).resolve().parent.parent / "site" / "css"


def _lum(h):
    c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    c = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def _ratio(a, b):
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def test_disabled_play_contrast():
    rp = (CSS / "replay.css").read_text()
    m = re.search(r"\.rp \.rp-play:disabled \{ background: var\(--rp-(\w+)\); color: var\(--rp-(\w+)\);", rp)
    assert m
    bgk, fgk = m.groups()
    site = (CSS / "site.css").read_text()
    names = {"hair": "line", "secondary": "ink2", "muted": "mute"}
    # light theme: first --line / --ink2 ; dark theme: the later declarations
    lines = re.findall(r"--line:\s*(#[0-9a-fA-F]{6})", site)
    ink2 = re.findall(r"--ink2:\s*(#[0-9a-fA-F]{6})", site)
    assert len(lines) >= 2 and len(ink2) >= 2
    assert names[bgk] == "line" and names[fgk] == "ink2"
    for i in (0, 1):
        assert _ratio(lines[i], ink2[i]) >= 4.5
