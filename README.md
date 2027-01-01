# Benchmaxxing

Open inference benchmarks you can watch, and check. **https://benchmaxxing.io**

A slop benchmark page for your enjoyment, with one serious idea underneath: submitters send their **full
token-by-token trace**, not their results. The server rebuilds every prompt from a one-time challenge, checks the run,
and computes every number itself. Anyone can replay any run at the speed it happened.

## Submit a run

1. Get a key at https://benchmaxxing.io/submit
2. Run the suite against any OpenAI-compatible streaming server (vLLM, SGLang, llama.cpp, TensorRT-LLM, Flare, yours):

```bash
curl -O https://benchmaxxing.io/bmx.py
pip install aiohttp
export BMX_KEY=bmx_...
python3 bmx.py run --base http://127.0.0.1:8000 --hf-id Qwen/Qwen3-32B --quant FP8 --submit
```

Use `--scenes c1,c8,c64` for a quicker pass. The method, metrics and every check are at https://benchmaxxing.io/method

NVIDIA, AMD and Intel GPUs are detected on their own, and their power is sampled for tokens per joule when the server runs on the same machine: nvidia-smi on NVIDIA, the kernel's hwmon readings on AMD and Intel Arc (no ROCm or oneAPI tool required; `amd-smi`, `rocm-smi`, `xpu-smi` or `lspci` only supply nicer names).

## The suite (`bmx-suite-1`)

| Scene | What it runs |
|---|---|
| `c1` to `c64` | 1, 8, 16, 32 and 64 different coding tasks at once, cold prompts, 1,100-token answers |
| `c128` to `c1024` | Optional high-concurrency scenes (128, 256, 512 and 1,024 agents at once, 1,024 distinct cold prompts, scaled output caps 550 / 300 / 180 / 120 tokens); run with `--scenes high` or `--scenes all` |
| `ctx32k` | 16 code reviews at once, each over ~32K tokens of real source (CPython 3.12 stdlib) |
| `ctx128k` | one code review over ~125K tokens of real source |

## Model evaluations

When the `BMX_FRONTIER_SHA256` variable pins the SHA-256 digest of an approved aggregate snapshot file at `$BMX_DATA/frontier.json`, the PTBench Frontier dashboard serves `/` and `/evaluations`. The Speed board stays at `/board`. Requests to `/evaluations?download=csv` serve the same scores, and invalid pinned data yields an HTTP 503 response. Leaving `BMX_FRONTIER_SHA256` unset retains the previous website. Never put raw answers, question text or private snapshots into `site/` or anywhere else in the repository. See `tests/test_frontier.py` for the synthetic snapshot schema.

### Study archive

`/evaluations` holds PureTensor's own tests of whether a model gets the work right: six studies, each on its own page
(`/evaluations/workday-3`, `workday-100`, `scheduling`, `checkpoint-update`, `clients`, `wording`) with the data as `/evaluations/<study>.json`
(the file unchanged) and `/evaluations/<study>.csv` (one row per attempt, generated). The old `/results` answers 301 to `/evaluations`.
Every number on a page is computed from the data files in Python (standard library only) when the app loads them, and
the words live in `server/benchmaxxing/evals_content.py`. A sentence there that quotes a result carries a `{name}` that `evals.py` fills from
the study's `facts`, so a result cannot appear on a page unless the data gives it. Numbers typed in the text describe the design (tasks per category, settings, versions, run dates); `{n_w}` and `{n_W}` write a whole number from 0 to 20 as a word.

### Add a system to a study

1. In `site/evaluations/<study>.json` add an entry to `systems` with `id`, `name`, `run` (`"local"` for our own GPUs, `"client"` for a vendor's client, `"api"` for a vendor's API) and `added` (a date),
   and its outcomes: a string with one letter per task, in the order of `tasks` (`outcomes`), or for scheduling the number of checks passed and
   how each program ended (`checks`, `ends`). Keep the list in score order.
   Workday 3 also needs `thinking_level`, the level of the run by the name the system gives it (`"high"`, `"max"`). When that is the highest level the system offers, add
   `highest_level`: that `level` and the `source` where it was checked. The page shows such a row as Max and any other as High, and picks the sentence on our policy from the data. A run at a higher level replaces the row.
2. In `evals_content.py` add the system's run conditions to the study's `*_RUNS` table (where it ran, software, weights, notes). Settings shared by all systems are stated once in the study's `conditions`.
3. Read the study's findings, limits and `conditions` again. Counts follow the data, but a sentence that names systems or run dates may no longer be true. Add a line to `versions`.
4. Run `python -m pytest tests/test_evals.py`. Ranks, intervals, paired tests, difficulty and the contents of every figure follow from the data.

### Add a study

1. Put `site/evaluations/<id>.json` in place: `study` (the id), `unit`, the outcome `codes` (a letter for each way an attempt can end, with `"1"` for solved), `tasks` and the
   per-system or per-condition outcomes. Copy the closest existing file for its shape.
2. Add a `build` function for it in `evals.py` (it returns the numbers, the `facts` and the figures' data) and list it in `BUILD` and `ORDER`; add the CSV rows in `csv_text`.
3. Add the study to `STUDIES` in `evals_content.py`: name, question, finding, findings (each pointing at a figure id), figure titles and captions, task design, how the systems were run, grading,
   limits, run conditions, CSV columns and version history. List it in `INDEX["main"]` or `INDEX["supporting"]`.
4. Add `server/templates/eval_results_<id>.html` with the figures and tables, using the macros in `_evals.html` (`figure`, `tablefig`, `forest`, `shaded_table`, `pairs`, `paired_chart`, `histogram`, `bands`)
   and the helpers in `eval_charts.py`. Every study needs that file.
5. Add it to the tests: its numbers in `test_evals.py`, and its address to `PAGES` in `tests/browser/evals_checks.py`.

### What validates it

`evals.build` refuses a data file that does not hold together and says which file and which value: wrong length of an outcome string, a letter not in `codes`, a duplicate id, an unknown category,
a system list out of score order, an `added` that is not a real date, groups of related tasks of unequal size, a number of checks outside 0 to the checks per program, an ending that contradicts the checks, a total that does not add up
(`fresh_by_category`, follow-up counts), a condition with tasks not in the original, a missing run-conditions entry, or content that uses a `{fact}` the data does not give. A broken file
makes `/evaluations` answer 503 with the reason instead of a wrong page. `tests/test_evals.py` checks the published numbers, the refusals, the routes and downloads, and the wording rules (no "significantly" without
"adjusted", no interval for a perfect score, no em dashes, no private paths). `tests/test_browser_evals.py` opens all seven pages in a browser: no console errors or failed requests, no sideways scroll at 320, 390, 768 and
1440 px, every contents and figure link lands, the compare form works with JavaScript off, a picked system is marked in every figure, matrix cells have tooltips, and the JSON and CSV downloads parse and match the data.
It needs the system `python3` with Playwright and skips without it.

## Issues welcome

- **Bug** in the tool, the site or the API
- **Report a run** you think is wrong or faked (every trace is public, so show us what looks off)
- **Engine support**: your server streams but something breaks or timing comes out estimated
- **Suite ideas**: new scenes, metrics, or better checks

Open one at https://github.com/puretensor/benchmaxxing/issues

## Repository

| Path | What |
|---|---|
| `tool/bmx.py` | The bench tool. One file, needs Python 3.9+ and aiohttp. Also the suite definition the server imports. Frozen: tools in the wild depend on it. |
| `site/` | Static files: stylesheets, scripts, fonts, images, `suite/`, `bmx.py` (a byte copy of `tool/bmx.py`), `evaluations/` (the data files of the model evaluations). |
| `server/app.py` | Thin entry point (`app = create_app()`) and the `rescore` and `latency` commands. |
| `server/benchmaxxing/` | The server package, see below. |
| `server/templates/` | Jinja2 templates (autoescape on). One hashed inline snippet applies the theme before first paint; everything else is a file. |
| `server/requirements.txt` | Pinned runtime (Python 3.12). `requirements-dev.txt` adds the test tools. |
| `site/css/evals.css`, `site/js/evals.js` | Styles and the small script of the evaluations pages. The script only adds highlighting, tooltips and contents tracking: every page and the compare form work without it. |
| `server/templates/eval_*.html`, `_evals.html` | `eval_index.html` is the index, `eval_study.html` the frame of a study page (header, summary, results, methods, limits, data), `eval_results_<study>.html` the figures and tables of one study, and `_evals.html` the shared macros. |
| `tests/` | `python -m pytest`: scoring, API faults, views, charts, pages, the real client against a fake OpenAI endpoint. The older `unittest` files run under pytest too. |
| `VERSION` | The release number; `server/benchmaxxing/__init__.py` carries the same one and a test keeps them equal. |

### Server layout

| Module | Role |
|---|---|
| `config.py` | Settings from `BMX_DATA`, `BMX_FRONTIER_SHA256`, `BMX_SITE`, `BMX_ADMIN_TOKEN`, `BMX_IP_SALT`, `BMX_DEV`, `BMX_TRUSTED_PROXIES`, and the fixed limits. |
| `db.py` | SQLite: connections that always close, WAL, additive migrations (`PRAGMA user_version`), a stamp for caches. |
| `ratelimit.py` | In-memory per-key limiter with bounded memory. |
| `suite.py` | Suite definition (from `bmx.py`), corpus, `/api/suite` description. |
| `scoring.py` | Metrics and checks: the scoring contract. Computed only from the token trace. |
| `bundles.py` | Streaming gunzip with a hard cap, ingest in a worker thread (one at a time), atomic file writes, rescore. |
| `queries.py` | Every view as plain dicts: board, run, compare, submit, method. |
| `evals.py` | The model evaluations at `/evaluations`: loads and validates `site/evaluations/*.json`, computes every number the pages show (scores, intervals, paired tests, difficulty, failure breakdowns) and the CSV downloads, and refuses inconsistent data. |
| `evals_stats.py` | Wilson intervals, the exact group bootstrap (a convolution over group totals, no random draws), the exact McNemar test, Holm adjustment and difficulty bands. |
| `eval_charts.py` | Server-rendered SVG for the evaluations pages: interval plot, axes, histogram, dot, bar, dumbbell and lollipop plots, and the rows of the category and group tables. Templates reach it as `ev`. |
| `evals_content.py` | The words of the evaluations: names, questions, findings, limits, run conditions. Results in them are filled in from the data. |
| `charts.py` | Geometry for server-drawn SVG: scales, ticks, gap-aware paths, label placement. No colours. |
| `api.py`, `admin.py` | The JSON API (unchanged contract) and the admin routes. |
| `pages.py` | HTML routes, lenient parameters, security headers, template helpers (`asset()`, filters). |
| `dev.py` | Development-only static serving. |

Production runs one worker and stays under 400 MB. A bundle may be 30 MB gzipped and 12 MB once inflated (a full c1 to c64 run is
about 3.4 MB), and only keys known to the format are accepted, because JSON parsing can need 25 times the size of a hostile body.
At most two bundle bodies are received at once and each has two minutes to arrive; ingest checks one bundle at a time; up to three more
queue, and then the answer is 503 with `Retry-After`. A 503 does not use up the day's 30 submissions.

### Behind nginx

The app trusts `X-Real-IP` for the per-address limits, so nginx must set it, replacing whatever the client sent, and the app must listen
on `127.0.0.1` only (`uvicorn app:app --host 127.0.0.1`):

```nginx
location / {
    proxy_pass http://127.0.0.1:18797;
    proxy_set_header X-Real-IP $remote_addr;        # overwrite, never append ($proxy_add_x_forwarded_for)
    client_max_body_size 31m;
    client_body_timeout 60s;                        # a slow upload is dropped by nginx before it reaches the app
}
limit_conn_zone $binary_remote_addr zone=bmx_conn:10m;   # in http{}; then `limit_conn bmx_conn 10;` in the server block
```

If the app can be reached by anything but nginx, set `BMX_TRUSTED_PROXIES=127.0.0.1` (comma-separated peers): `X-Real-IP` is then
believed only from those addresses.

### Run it locally

```bash
python3 -m venv .venv && .venv/bin/pip install -r server/requirements-dev.txt
cd server && BMX_DEV=1 BMX_DATA=../devdata BMX_SITE=../site BMX_ADMIN_TOKEN=dev \
  ../.venv/bin/python -m uvicorn app:app --port 18797
```

`BMX_DEV=1` also serves `/static/` (from `site/`), `/bmx.py`, `/suite/`, `/og.png` and `/favicon.svg`; in production nginx serves
`/static/` and the app answers the pages and `/api/`.

### Static files and caching

Pages link every stylesheet, module and font as `/static/v-<8 hex>/css/site.css`, `/static/v-<8 hex>/js/site.js` and so on. The 8 hex
digits are a digest over the names and bytes of everything under `site/css`, `site/js`, `site/fonts` and `site/img`, so any change gives
every asset a new URL. Relative `import './ruler.js'` and `url(../fonts/...)` inherit the prefix, so a CDN or browser can never pair a
new page with an old module. The `v-` segment is not a directory: the file is the same without it.

For nginx, serve `/static/` from `site/`, ignore the version segment and cache the versioned URLs for good:

```nginx
location ~ ^/static/v-[0-9a-f]{8}/(.+)$ {
    alias /path/to/site/$1;
    add_header Cache-Control "public, max-age=31536000, immutable";
}
location /static/ {                       # unversioned URLs still work, with a short cache
    alias /path/to/site/;
    add_header Cache-Control "public, max-age=60";
}
```

Pages and `/api/` answers are not immutable; they keep the short `Cache-Control` and `ETag` the app sends. `/og.png`, `/favicon.svg`,
`/bmx.py` and `/suite/` are not versioned. The dev server (`BMX_DEV=1`) does the same as the nginx rules above. After changing the
link-preview numbers, regenerate the image with `python3 tool/make_og.py --base <running server>`. Re-score stored bundles after a rule change:
`python app.py rescore [--dry-run] [--all | RUN_ID ...]`.

### Inter-token latency

New submissions record client-observed gaps automatically. To populate the separate
`scene_latency` table for archived runs, run these commands from `server/` with
`BMX_DATA` pointing at the existing data directory.

```bash
python app.py latency --all --dry-run
python app.py latency --all
```

The command reads the original bundles one at a time. Repeating it preserves rows at the
current calculation version. The stored scores and the replay files stay unchanged.

| API | Latency fields |
| --- | --- |
| `/api/runs` and `/api/runs/{id}` | Eligible scenes include `itl_p95_ms`, `itl_p99_ms` and `itl_intervals`. |
| `/api/board?latency=1` | Include the fields without changing the sort. |
| `/api/board?sort=itl_p95_ms` or `?sort=itl_p99_ms` | Lowest first. Unavailable results follow all measured results. |

We require a timestamp and a server-confirmed single-token advance for every output token
in every stream. We pool consecutive gaps within streams, including zeros and excluding
first-token waits. The percentile is the value at one-based rank `ceil(p × N / 100)`
among the `N` sorted gaps. Timestamps have 0.1 ms resolution. Missing fields indicate
incomplete timing or no gaps. A measured zero is valid.

### Tests

```bash
.venv/bin/python -m pytest
BMX_PRODDATA=/path/to/copy-of-data .venv/bin/python -m pytest tests/test_prod_data.py   # optional: stored runs re-scored
```

Tests that need real runs skip without `BMX_PRODDATA`; the repository carries none of that data.

## Licence

MIT. The context corpus in `site/suite/` is CPython 3.12 standard library source under the PSF License; its text and copyright notice are in `site/suite/LICENSE-PSF.txt`.

Made by [PureTensor](https://puretensor.ai).
