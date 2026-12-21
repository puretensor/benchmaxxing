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
| `tool/bmx.py` | The bench tool. One file, needs Python 3.9+ and aiohttp. Also the suite definition the server imports. |
| `tool/build_results.py` | Bakes `site/results.json` into the tables in `site/results.html`. Run it after every edit to the JSON. |
| `site/` | The static site. `site/bmx.py` is a byte copy of `tool/bmx.py`. |
| `server/app.py` | FastAPI + SQLite API: keys, challenges, checks, scoring, boards, traces. |
| `tests/` | `python3 -m unittest discover -s tests`: GPU detection against fake sysfs trees, no GPU needed, and the Results page against its JSON. |

Run it locally:

```bash
cd server && BMX_DEV=1 BMX_DATA=../devdata BMX_SITE=../site BMX_ADMIN_TOKEN=dev \
  python3 -m uvicorn app:app --port 18797
```

## Licence

MIT. The context corpus in `site/suite/` is CPython 3.12 standard library source under the PSF License.

Made by [PureTensor](https://puretensor.ai).
