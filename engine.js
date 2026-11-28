/* Main-thread engine: owns the two Web Workers (wasm ffmpeg, Pyodide) for ONE job and
 * exposes the backend interface pipeline.js expects. Workers are created per job and
 * terminated afterwards so every byte of wasm memory is released.
 *
 * Two ffmpeg engines:
 *   mt = ffmpeg n9.0.2 (the version of the Converter's own ffmpeg), multi-thread wasm. Needs SharedArrayBuffer,
 *        i.e. a cross-origin-isolated page (index.html registers coi-sw.js, which adds COOP/COEP on a static host).
 *   st = ffmpeg 5.1.4 single-thread wasm with its old command lines. Used automatically when the page is not
 *        isolated, there are too few hardware threads, or the multi-thread engine fails at run time.
 */
import { runJob, FORMAT } from './pipeline.js';

export { FORMAT };

// Fixed, hard-coded limits (wasm32 memory). The clip itself is fixed at the original's default length.
export const LIMITS = Object.freeze({
  maxImageBytes: 30 * 1024 * 1024,
  maxImagePixels: 40 * 1000 * 1000,
});

export const ENGINES = Object.freeze({
  mt: Object.freeze({
    id: 'mt', modern: true,
    worker: 'ffmpeg-worker-mt.js?core=n9.0.2',
    label: 'ffmpeg 9.0.2, multi-thread',
    note: 'the same ffmpeg version as the Converter',
  }),
  st: Object.freeze({
    id: 'st', modern: false,
    worker: 'ffmpeg-worker.legacy514.js',
    label: 'ffmpeg 5.1.4, single-thread',
    note: 'FALLBACK: picture data differs from the Converter’s ffmpeg 9.0.2',
  }),
});
const MIN_THREADS = 2;

/** Can the multi-thread engine run on this page? Returns { mt: boolean, reason: string, threads: number }. */
export function engineAvailability() {
  const threads = Math.max(1, Math.min(16, Number(navigator.hardwareConcurrency) || 1));
  if (!self.crossOriginIsolated) {
    return { mt: false, threads, reason: 'the page is not cross-origin isolated (service worker unavailable, blocked or not active yet)' };
  }
  if (typeof SharedArrayBuffer !== 'function') { return { mt: false, threads, reason: 'SharedArrayBuffer is not available' }; }
  if (threads < MIN_THREADS) { return { mt: false, threads, reason: `only ${threads} hardware thread(s)` }; }
  return { mt: true, threads, reason: '' };
}

/** One-line description of the engine the next job will use (shown near the output). */
export function engineStatus() {
  const a = engineAvailability();
  const e = a.mt ? ENGINES.mt : ENGINES.st;
  return { id: e.id, text: `Engine: ${e.label} (${e.note}${a.mt ? `; ${a.threads} threads` : `; multi-thread unavailable: ${a.reason}`}).`, fallback: !a.mt };
}

function rpc(worker, onPush, tag) {
  let seq = 0;
  const pending = new Map();
  const fail = (er) => { er[tag] = true; return er; };
  worker.onmessage = (e) => {
    const d = e.data;
    if (d.id === undefined) { if (onPush) { onPush(d); } return; }
    const p = pending.get(d.id);
    if (!p) { return; }
    pending.delete(d.id);
    if (d.ok) { p.resolve(d.result); } else { const er = new Error(d.error); er.tail = d.tail; p.reject(fail(er)); }
  };
  worker.onerror = (e) => {
    const er = fail(new Error('worker crashed: ' + (e.message || 'unknown error (likely out of memory)')));
    for (const p of pending.values()) { p.reject(er); }
    pending.clear();
  };
  return (op, a, transfer) => new Promise((resolve, reject) => {
    const id = ++seq;
    pending.set(id, { resolve, reject });
    worker.postMessage({ id, op, a }, transfer || []);
  });
}

export function friendlyError(err) {
  const m = String((err && err.message) || err);
  if (/memory|enlarge|alloc|oom|worker crashed|RangeError|Aborted\(\)/i.test(m) && !/PhotoError/.test(m)) {
    return 'The browser ran out of memory while encoding. Close other tabs and try again, or use a smaller picture.';
  }
  return m.replace(/^(app\.photo\.)?PhotoError:\s*/, '');
}

async function attempt(eng, threads, { kind, format, input, prefix, title, onStage, onLog, onProgress, onEngine, signal }) {
  const wf = new Worker(eng.worker);
  const wp = new Worker('py-worker.js', { type: 'module' });
  const dispose = () => { wf.terminate(); wp.terminate(); };
  const aborted = new Promise((_, reject) => {
    if (signal) { signal.addEventListener('abort', () => { dispose(); reject(new Error('cancelled')); }); }
  });
  aborted.catch(() => {});
  const work = async () => {
    const callF = rpc(wf, (d) => { if (d.log !== undefined && onLog) { onLog('[ffmpeg] ' + d.log); } if (d.progress !== undefined && onProgress) { onProgress(d.progress); } }, 'ffFault');
    const callP = rpc(wp, (d) => { if (d.log !== undefined && onLog) { onLog(d.log); } }, 'pyFault');
    onStage('init', `Loading ${eng.label} and Python (first run downloads about ${eng.id === 'mt' ? '36' : '47'} MB)`);
    const [, pyInfo] = await Promise.all([callF('init', {}), callP('init', {})]);
    if (onLog) { onLog('[engine] ' + pyInfo + ' (Pyodide 314.0.8); ' + eng.label + ' ready'); }
    if (onEngine) { onEngine(eng); }
    const ff = {
      modern: eng.modern,
      threads: eng.id === 'mt' ? threads : 1,
      label: eng.label,
      write: (name, data) => callF('write', { name, data }),
      read: (name) => callF('read', { name }),
      unlink: (name) => callF('unlink', { name }),
      exec: async (args) => {
        const r = await callF('exec', { args });
        ff.lastTail = r.tail;
        if (r.rc !== 0 && onLog) { onLog('[ffmpeg] exit ' + r.rc + '; last lines: ' + r.tail.join(' | ')); }
        return r.rc;
      },
    };
    const py = {
      writeFile: (path, data) => callP('writeFile', { path, data }),
      readFile: (path) => callP('readFile', { path }),
      unlink: (path) => callP('unlink', { path }),
      call: (fn, ...args) => callP('call', { fn, args }),
    };
    return await runJob({ kind, format, py, ff, input, prefix, title, onStage, onLog });
  };
  try {
    return await Promise.race([work(), aborted]);
  } finally {
    dispose();
  }
}

/** Runs one job on the best engine; falls back to the 5.1.4 single-thread engine when the multi-thread one cannot run
 *  or fails for an engine reason (not for a bad picture, not on cancel). */
export async function encodeJob(opts) {
  const a = engineAvailability();
  const log = opts.onLog || (() => {});
  if (a.mt) {
    try {
      return await attempt(ENGINES.mt, a.threads, opts);
    } catch (e) {
      const cancelled = e && e.message === 'cancelled';
      if (cancelled || e.pyFault || e.userError) { throw e; }
      log('[engine] multi-thread engine failed (' + (e && e.message ? e.message : e) + '); falling back to ' + ENGINES.st.label);
      if (opts.onFallback) { opts.onFallback('the multi-thread engine failed: ' + String((e && e.message) || e).slice(0, 120)); }
    }
  } else {
    log('[engine] multi-thread engine not used: ' + a.reason);
  }
  return attempt(ENGINES.st, 1, opts);
}

/** One-off: report the ffmpeg build the page really runs. */
export async function ffmpegVersion() {
  const a = engineAvailability();
  const eng = a.mt ? ENGINES.mt : ENGINES.st;
  const wf = new Worker(eng.worker);
  try {
    const call = rpc(wf, null, 'ffFault');
    await call('init', {});
    const lines = await call('version', {});
    return lines.join('\n');
  } finally { wf.terminate(); }
}
