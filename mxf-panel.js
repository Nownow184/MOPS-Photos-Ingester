/* Shared output panel logic for the Photo and Credit tabs.
 * The markup lives in index.html (elements marked data-r="..."); content inputs come from the tab,
 * the output formats are hard-coded constants (pipeline.js). */
import { encodeJob, friendlyError, engineStatus } from './engine.js';

const WEIGHTS = { qtrle: [0, 0.04], encode: [0.04, 0.80], patch: [0.84, 0.04], mux: [0.88, 0.07], gate: [0.95, 0.05] };

const STAMP_PREFIX = '! ERROR - PLAYOUT SERVER TEST REQUIRED ! ';

// A plain (non-shared) ArrayBuffer copy, served as a generic binary download: some browsers refuse or mishandle
// Blobs built from views of shared or larger buffers.
function plainBlob(bytes) {
  const copy = new Uint8Array(bytes.length);
  copy.set(bytes);
  return new Blob([copy.buffer], { type: 'application/octet-stream' });
}

function saveBlob(blob, name) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url; a.download = name; a.rel = 'noopener'; a.style.display = 'none';
  document.body.appendChild(a); a.click();
  setTimeout(() => { a.remove(); URL.revokeObjectURL(url); }, 60000);
}

const mb = (n) => `${(n / 1048576).toFixed(1)} MB`;

export function bindPanel(root, cfg) {
  // cfg: { kind, format: () => 'mxf'|'mp4', canStart: () => bool, getInput: async () => ({input, fallbackName}), autoDownload }
  const q = (n) => root.querySelector(`[data-r="${n}"]`);
  const engineEl = q('engine');
  const showEngine = (text, bad) => { engineEl.textContent = text; engineEl.classList.toggle('engine-fallback', Boolean(bad)); };
  const st0 = engineStatus(); showEngine(st0.text, st0.fallback);
  const go = q('go'), cancel = q('cancel'), status = q('status'), bar = q('bar'), err = q('err'), stamp = q('stamp');
  const results = q('results'), logEl = q('log');
  const gos = [go, ...(cfg.extraGo || [])];
  const setGo = (off) => { for (const b of gos) { b.disabled = off; } };
  let urls = [], running = false, ctrl = null, t0 = 0, timer = null, stageText = '', noteText = '', logLines = [];

  function log(line) {
    logLines.push(String(line).split(STAMP_PREFIX).join(''));
    if (logLines.length > 600) { logLines = logLines.slice(-500); }
    logEl.textContent = logLines.join('\n');
  }
  function tick() { status.textContent = `${stageText}${noteText ? '  |  ' + noteText : ''} (${Math.round((performance.now() - t0) / 1000)} s)`; }
  function clearResults() {
    for (const u of urls) { URL.revokeObjectURL(u); }
    urls = []; results.textContent = ''; stamp.hidden = true; err.hidden = true;
  }

  async function run() {
    clearResults(); logLines = []; logEl.textContent = ''; noteText = '';
    let prepared;
    try { prepared = await cfg.getInput(); } catch (e) { err.textContent = e.message; err.hidden = false; return; }
    const format = cfg.format();
    running = true; setGo(true); cancel.hidden = false; bar.hidden = false; bar.value = 0;
    ctrl = new AbortController(); t0 = performance.now(); timer = setInterval(tick, 500);
    const prefix = q('prefix').value;
    const title = q('title').value || prepared.fallbackName || '';
    let done = false;
    try {
      const res = await encodeJob({
        kind: cfg.kind, format, input: prepared.input, prefix, title, signal: ctrl.signal, onLog: log,
        onEngine: (eng) => { showEngine(eng.status, eng.id !== 'mt'); },
        onFallback: () => { showEngine('Compatibility mode (slower).', true); },
        onStage: (s, m) => {
          if (s === 'note') { noteText = m; log('[note] ' + m); tick(); return; }
          stageText = m;
          const w = WEIGHTS[s];
          const mm = /\((\d+)\/(\d+)\)/.exec(m);
          if (w && mm) { bar.value = 0.16 + 0.84 * ((+mm[1] - 1) + w[0] + w[1] * 0.5) / (+mm[2]); }
          else if (s === 'mp4') { bar.value = 0.3; } else if (s === 'prepare') { bar.value = 0.1; } else if (s === 'init') { bar.value = 0.02; }
          tick();
        },
      });
      done = true;
      showResults(res);
    } catch (e) {
      if (!(ctrl && ctrl.signal.aborted)) { err.textContent = friendlyError(e); err.hidden = false; log('[error] ' + ((e && e.stack) || e)); }
      else { status.textContent = 'Cancelled.'; }
    } finally {
      clearInterval(timer); running = false; cancel.hidden = true; bar.hidden = true; setGo(!cfg.canStart());
      if (done) { status.textContent = `Finished in ${Math.round((performance.now() - t0) / 1000)} s.`; }
    }
  }

  function showResults(res) {
    const good = res.outputs.filter((o) => !o.stamped && o.ok !== false);
    if (good.length !== res.outputs.length) {         // never hand over a file that failed its own check
      stamp.textContent = 'The file failed its final check and was not saved. Please try again.';
      stamp.hidden = false;
      bar.value = 1;
      window.__lastResult = { base: res.base, failed: true, outputs: res.outputs.map((o) => ({ name: o.name, ok: o.ok, stamped: o.stamped, message: o.message, size: o.bytes.length })) };
      return;
    }
    const blobs = [];
    for (const o of good) {
      const blob = plainBlob(o.bytes);
      blobs.push({ blob, name: o.name });
      const url = URL.createObjectURL(blob); urls.push(url);
      const row = document.createElement('div'); row.className = 'result';
      const info = document.createElement('span'); info.className = 'note';
      info.textContent = `Saved ${o.name} (${mb(o.bytes.length)})  `;
      const a = document.createElement('a'); a.href = url; a.download = o.name; a.className = 'link';
      a.textContent = 'save again';
      row.append(info, a);
      results.append(row);
    }
    bar.value = 1;
    blobs.forEach((b, i) => setTimeout(() => {      // automatic save, a moment apart; 'save again' stays as the fallback
      try { saveBlob(b.blob, b.name); log(`[save] ${b.name}: download started`); }
      catch (e) {
        log('[save] automatic download failed: ' + ((e && e.message) || e));
        const hint = document.createElement('p'); hint.className = 'note';
        hint.textContent = 'The browser blocked the automatic download. Click "save again".';
        results.append(hint);
      }
    }, i * 800));
    window.__lastResult = { base: res.base, outputs: res.outputs.map((o) => ({ name: o.name, ok: o.ok, stamped: o.stamped, message: o.message, size: o.bytes.length, uidSeed: o.uidSeed })) };
  }

  go.addEventListener('click', run);
  cancel.addEventListener('click', () => { if (ctrl) { ctrl.abort(); } });
  return { setEnabled(on) { if (!running) { setGo(!on); } }, run, isRunning: () => running };
}
