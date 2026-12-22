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
| `ctx32k` | 16 code reviews at once, each over ~32K tokens of real source (CPython 3.12 stdlib) |
| `ctx128k` | one code review over ~125K tokens of real source |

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
| `site/` | Static files: stylesheets, scripts, fonts, images, `suite/`, `bmx.py` (a byte copy of `tool/bmx.py`), `results.json`. |
| `server/app.py` | Thin entry point (`app = create_app()`) and the `rescore` command. |
| `server/benchmaxxing/` | The server package, see below. |
| `server/templates/` | Jinja2 templates (autoescape on). One hashed inline snippet applies the theme before first paint; everything else is a file. |
| `server/requirements.txt` | Pinned runtime (Python 3.12). `requirements-dev.txt` adds the test tools. |
| `tests/` | `python -m pytest`: scoring, API faults, views, charts, pages, the real client against a fake OpenAI endpoint. The older `unittest` files run under pytest too. |
| `VERSION` | The release number; `server/benchmaxxing/__init__.py` carries the same one and a test keeps them equal. |

### Server layout

| Module | Role |
|---|---|
| `config.py` | Settings from `BMX_DATA`, `BMX_SITE`, `BMX_ADMIN_TOKEN`, `BMX_IP_SALT`, `BMX_DEV`, `BMX_TRUSTED_PROXIES`, and the fixed limits. |
| `db.py` | SQLite: connections that always close, WAL, additive migrations (`PRAGMA user_version`), a stamp for caches. |
| `ratelimit.py` | In-memory per-key limiter with bounded memory. |
| `suite.py` | Suite definition (from `bmx.py`), corpus, `/api/suite` description. |
| `scoring.py` | Metrics and checks: the scoring contract. Computed only from the token trace. |
| `bundles.py` | Streaming gunzip with a hard cap, ingest in a worker thread (one at a time), atomic file writes, rescore. |
| `queries.py` | Every view as plain dicts: board, run, compare, submit, method. |
| `results.py` | The published task-suite scores: ranks, ties, ceiling, difficulty levels, and the refusals on inconsistent data. |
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

### Tests

```bash
.venv/bin/python -m pytest
BMX_PRODDATA=/path/to/copy-of-data .venv/bin/python -m pytest tests/test_prod_data.py   # optional: stored runs re-scored
```

Tests that need real runs skip without `BMX_PRODDATA`; the repository carries none of that data.

## Licence

MIT. The context corpus in `site/suite/` is CPython 3.12 standard library source under the PSF License; its text and copyright notice are in `site/suite/LICENSE-PSF.txt`.

Made by [PureTensor](https://puretensor.ai).
