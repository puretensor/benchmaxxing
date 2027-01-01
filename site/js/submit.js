// Submit page: the key form and the live command builder. The page is complete without this file: the builder is a GET
// form the server answers with the same command, and the key can be made with curl.
import { wireCopy } from './site.js';

const CORE_ORDER = ['c1', 'c8', 'c16', 'c32', 'c64', 'ctx32k', 'ctx128k'];
const ORDER = ['c1', 'c8', 'c16', 'c32', 'c64', 'c128', 'c256', 'c512', 'c1024', 'ctx32k', 'ctx128k'];
const ENGINES = ['', 'vllm', 'sglang', 'llama.cpp', 'trtllm', 'flare', 'ember'];
const isCore = (sc) => sc.length === CORE_ORDER.length && CORE_ORDER.every((x, i) => sc[i] === x);
// the same rules the server applies to the builder's query string, so the page and a reload agree
const RULES = {
  base: /^https?:\/\/[A-Za-z0-9._:[\]-]+(\/[A-Za-z0-9._~%/-]*)?$/,
  hf_id: /^[A-Za-z0-9][A-Za-z0-9._-]{0,95}\/[A-Za-z0-9][A-Za-z0-9._-]{0,95}$/,
  quant: /^[A-Za-z0-9._+ -]{1,40}$/,
};
const WHY = {
  base: 'Use http:// or https:// and the server root, with no /v1 on the end.',
  hf_id: 'Use the form org/model, like Qwen/Qwen3-32B.',
  quant: 'Letters, digits and . _ + - only, up to 40 characters.',
  gpu_count: 'A whole number from 1 to 1024.',
  vram_gb: 'A whole number from 1 to 1024.',
};
const DEFAULT_BASE = 'http://127.0.0.1:8000';

// ---- shell quoting: what Python's shlex.quote does. Safe words pass through, everything else goes in single quotes.
export function shq(s) {
  s = String(s);
  if (s === '') return "''";
  return /^[A-Za-z0-9_@%+=:,./-]+$/.test(s) ? s : "'" + s.replace(/'/g, "'\"'\"'") + "'";
}
const clean = (v, n) => String(v ?? '').replace(/[\u0000-\u001f\u007f]/g, '').trim().slice(0, n);

// Every flag below is one `python3 bmx.py run` accepts. A value that starts with a dash goes in the --name=value form,
// because argparse would read it as another option.
export function buildCommand(s, key = 'bmx_...') {
  const p = ['python3', 'bmx.py', 'run'];
  const flag = (name, value) => { value = String(value); p.push(...(value.startsWith('-') ? [`${name}=${value}`] : [name, value])); };
  flag('--base', s.base || DEFAULT_BASE);
  flag('--hf-id', s.hf_id || 'ORG/MODEL');
  if (s.quant) flag('--quant', s.quant);
  if (s.engine) flag('--engine', s.engine);
  if (s.command) flag('--command', s.command);
  if (s.gpu_name) {
    flag('--gpu-name', s.gpu_name);
    flag('--gpu-count', s.gpu_count || 1);
    if (s.vram_gb) flag('--vram-gb', s.vram_gb);
  }
  const scenes = ORDER.filter((x) => (s.scenes || []).includes(x));
  if (scenes.length && !isCore(scenes)) flag('--scenes', scenes.join(','));
  p.push('--submit');
  return `export BMX_KEY=${key}\n` + p.map(shq).join(' ');
}

// What the form holds, with the same leniency as the server: a value that fails its rule is left out and the reason shown.
export function readForm(form) {
  const f = form.elements;
  const issues = {};
  const take = (name, max) => clean(f[name]?.value, max);
  const out = { scenes: [...form.querySelectorAll('input[name=scenes]:checked')].map((i) => i.value) };
  const ruled = (name, max) => {
    const v = take(name, max);
    if (!v) return '';
    if (RULES[name].test(v)) return v;
    issues[name] = WHY[name];
    return '';
  };
  out.base = ruled('base', 200).replace(/\/+$/, '');
  out.hf_id = ruled('hf_id', 200);
  out.quant = ruled('quant', 40);
  const eng = take('engine', 20);
  out.engine = ENGINES.includes(eng) ? eng : '';
  out.command = take('command', 300);
  out.gpu_name = take('gpu_name', 80);
  for (const k of ['gpu_count', 'vram_gb']) {
    const v = take(k, 5);
    if (!v) { out[k] = 0; continue; }
    const n = /^\d+$/.test(v) ? parseInt(v, 10) : 0;
    if (n > 0 && n <= 1024) out[k] = n; else { out[k] = 0; issues[k] = WHY[k]; }
  }
  if ((out.gpu_count || out.vram_gb) && !out.gpu_name) issues.gpu_name = 'Add the GPU name, or these two are left out of the command.';
  return { state: out, issues };
}

if (document.getElementById('builder')) init();

function init() {
  const html = document.documentElement;
  const form = document.getElementById('builder');
  const out = document.getElementById('cmd-main');
  const warn = document.getElementById('b-warn');
  let key = null;

  // ---- the key form
  const kf = document.getElementById('key-form');
  if (kf) {
    kf.hidden = false;
    const handle = document.getElementById('handle');
    const contact = document.getElementById('contact');
    const btn = document.getElementById('key-btn');
    const msg = document.getElementById('key-msg');
    const pattern = new RegExp(kf.dataset.pattern);
    const say = (t, bad = true) => { msg.textContent = t; msg.classList.toggle('bad', bad && !!t); handle.toggleAttribute('aria-invalid', bad && !!t); };
    handle.addEventListener('input', () => { if (msg.textContent) say(''); });

    kf.addEventListener('submit', async (ev) => {
      ev.preventDefault();
      const h = handle.value.trim().toLowerCase();
      if (!pattern.test(h)) {
        say(`${kf.dataset.rule[0].toUpperCase()}${kf.dataset.rule.slice(1)}.`);
        handle.focus();
        return;
      }
      btn.disabled = true;
      btn.setAttribute('aria-busy', 'true');
      say('Making your key.', false);
      try {
        const r = await fetch(kf.dataset.endpoint, {
          method: 'POST', headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
          body: JSON.stringify({ handle: h, contact: contact.value.trim() }),
        });
        let body = null;
        try { body = await r.json(); } catch { /* not JSON */ }
        if (r.ok && body?.key) { showKey(body); return; }
        if (r.status === 409) { say('That handle is taken. Pick another.'); handle.focus(); handle.select(); }
        else if (r.status === 429) say('Too many keys from this address today. Use a key you already have, or try again tomorrow.');
        else if (r.status === 400) { say(typeof body?.detail === 'string' ? body.detail.replace(/^handle: /, 'Handle: ') : 'The handle was not accepted.'); handle.focus(); }
        else say('The server could not make a key just now. Try again in a minute.');
      } catch {
        say('Could not reach the server. Check your connection and try again.');
      } finally {
        if (!key) { btn.disabled = false; btn.removeAttribute('aria-busy'); }
      }
    });

    function showKey(body) {
      key = body.key;
      say('', false);
      handle.value = body.handle;
      handle.readOnly = true;
      contact.readOnly = true;
      btn.hidden = true;
      msg.hidden = true;
      const box = document.getElementById('key-out');
      document.getElementById('ko-handle').textContent = body.handle;
      document.querySelector('#key-val code').textContent = body.key;
      box.hidden = false;
      document.querySelector('.curl')?.setAttribute('hidden', '');
      wireCopy(box);
      box.focus();
      refresh(false);
    }
  }

  // ---- the builder
  function refresh(updateUrl = true) {
    const { state, issues } = readForm(form);
    out.textContent = '';
    const code = document.createElement('code');
    code.textContent = buildCommand(state, key || 'bmx_...');
    out.append(code);
    // field messages: the hint under a field turns into the reason while the value is not used
    for (const el of form.elements) {
      if (!el.name || el.type === 'checkbox') continue;
      const hint = el.closest('label')?.querySelector('.hint');
      const bad = issues[el.name];
      el.toggleAttribute('aria-invalid', !!bad);
      if (hint) {
        hint.dataset.was ??= hint.textContent;
        hint.textContent = bad || hint.dataset.was;
        hint.classList.toggle('bad', !!bad);
      }
    }
    warn.textContent = !state.hf_id ? 'Add the model above before you run this: a run without one cannot be submitted.' : '';
    warn.classList.toggle('on', !!warn.textContent);
    if (updateUrl) {
      const q = new URLSearchParams();
      if (state.base && state.base !== DEFAULT_BASE) q.set('base', state.base);
      for (const k of ['hf_id', 'quant', 'engine', 'command', 'gpu_name']) if (state[k]) q.set(k, state[k]);
      if (state.gpu_name) { if (state.gpu_count) q.set('gpu_count', state.gpu_count); if (state.vram_gb) q.set('vram_gb', state.vram_gb); }
      const sc = ORDER.filter((x) => state.scenes.includes(x));
      if (sc.length && !isCore(sc)) q.set('scenes', sc.join(','));
      history.replaceState(null, '', location.pathname + (q.size ? '?' + q : '') + '#builder');
    }
  }
  form.addEventListener('submit', (e) => { e.preventDefault(); refresh(); });
  form.addEventListener('input', () => refresh());
  form.addEventListener('change', () => refresh());
  refresh(false);
  wireCopy();
}
