# Contributing

Issues are the main way in: bugs, suspicious runs, engine quirks and suite ideas all help.

Pull requests are welcome for the tool, site and server. Keep `tool/bmx.py` a single file with no dependency beyond
aiohttp, and copy it to `site/bmx.py` when you change it. Anything that changes prompts, scenes or scoring changes what
a run means, so open an issue first: those land as a new suite version, never as an edit to `bmx-suite-1`.

The tables in `site/results.html` are baked from `site/results.json`. Edit the JSON, then run
`python3 tool/build_results.py` and commit both.

Security problems: please use GitHub's private vulnerability reporting (Security tab) rather than a public issue.
