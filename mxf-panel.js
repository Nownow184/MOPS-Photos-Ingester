/* Shared output panel logic for the Photo and Credit tabs.
 * The markup lives in index.html (elements marked data-r="..."); content inputs come from the tab,
 * the output formats are hard-coded constants (pipeline.js). */
import { encodeJob, friendlyError, engineStatus } from './engine.js';

const WEIGHTS = { qtrle: [0, 0.04], encode: [0.04, 0.80], patch: [0.84, 0.04], mux: [0.88, 0.07], gate: [0.95, 0.05] };

function saveBlob(blob, name) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url; a.download = name; a.style.display = 'none';
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}

export function bindPanel(root, cfg) {
  // cfg: { kind, format: () => 'mxf'|'mp4', canStart: () => bool, getInput: async () => ({input, fallbackName}), autoDownload }
  const q = (n) => root.querySelector(`[data-r="${n}"]`);
  const engineEl = q('engine');
  const showEngine = (text, bad) => { engineEl.textContent = text; engineEl.classList.toggle('engine-fallback', Boolean(bad)); };
  const st0 = engineStatus(); showEngine(st0.text, st0.fallback);
  const go = q('go'), cancel = q('cancel'), status = q('status'), bar = q('bar'), err = q('err'), stamp = q('stamp');
  const results = q('results'), logEl = q('log');
  let urls = [], running = false, ctrl = null, t0 = 0, timer = null, stageText = '', logLines = [];

  function log(line) {
    logLines.push(String(line));
    if (logLines.length > 600) { logLines = logLines.slice(-500); }
    logEl.textContent = logLines.join('\n');
  }
  function tick() { status.textContent = `${stageText} (${Math.round((performance.now() - t0) / 1000)} s)`; }
  function clearResults() {
    for (const u of urls) { URL.revokeObjectURL(u); }
    urls = []; results.textContent = ''; stamp.hidden = true; err.hidden = true;
  }

  async function run() {
    clearResults(); logLines = []; logEl.textContent = '';
    let prepared;
    try { prepared = await cfg.getInput(); } catch (e) { err.textContent = e.message; err.hidden = false; return; }
    const format = cfg.format();
    running = true; go.disabled = true; cancel.hidden = false; bar.hidden = false; bar.value = 0;
    ctrl = new AbortController(); t0 = performance.now(); timer = setInterval(tick, 500);
    const prefix = q('prefix').value;
    const title = q('title').value || prepared.fallbackName || '';
    let done = false;
    try {
      const res = await encodeJob({
        kind: cfg.kind, format, input: prepared.input, prefix, title, signal: ctrl.signal, onLog: log,
        onEngine: (eng) => { showEngine(`Engine used: ${eng.label} (${eng.note}).`, eng.id !== 'mt'); },
        onFallback: (why) => { showEngine(`Engine: switching to ffmpeg 5.1.4 single-thread FALLBACK (${why}). Picture data differs from the Converter\u2019s.`, true); },
        onStage: (s, m) => {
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
      clearInterval(timer); running = false; cancel.hidden = true; bar.hidden = true; go.disabled = !cfg.canStart();
      if (done) { status.textContent = `Finished in ${Math.round((performance.now() - t0) / 1000)} s.`; }
    }
  }

  function showResults(res) {
    let anyStamped = false;
    const blobs = [];
    for (const o of res.outputs) {
      const blob = new Blob([o.bytes], { type: o.name.endsWith('.mp4') ? 'video/mp4' : 'application/mxf' });
      blobs.push({ blob, name: o.name });
      const url = URL.createObjectURL(blob); urls.push(url);
      const row = document.createElement('div'); row.className = 'result' + (o.stamped ? ' bad' : '');
      const a = document.createElement('a'); a.href = url; a.download = o.name;
      const info = document.createElement('span'); info.className = 'note';
      const size = `${(o.bytes.length / 1048576).toFixed(1)} MB`;
      const chk = o.name.endsWith('.mp4') ? '' : (o.ok ? '  -  header check passed' : '  -  HEADER CHECK FAILED');
      info.textContent = `${o.name}  -  ${size}${chk}`;
      if (cfg.autoDownload) { a.className = 'link'; a.textContent = 'save again'; row.append(info, a); }
      else { a.className = 'btn primary'; a.textContent = `Download ${o.label}`; row.append(a, info); }
      results.append(row);
      if (o.stamped) { anyStamped = true; }
    }
    if (anyStamped) {
      stamp.textContent = 'ERROR - PLAYOUT SERVER TEST REQUIRED. At least one file failed its own header check and is named with the "! ERROR - PLAYOUT SERVER TEST REQUIRED ! " prefix. Never play it to air.';
      stamp.hidden = false;
    }
    bar.value = 1;
    if (cfg.autoDownload) {                         // one click delivers every file, a moment apart
      blobs.forEach((b, i) => setTimeout(() => saveBlob(b.blob, b.name), i * 800));
    }
    window.__lastResult = { base: res.base, outputs: res.outputs.map((o) => ({ name: o.name, ok: o.ok, stamped: o.stamped, message: o.message, size: o.bytes.length, uidSeed: o.uidSeed })) };
  }

  go.addEventListener('click', run);
  cancel.addEventListener('click', () => { if (ctrl) { ctrl.abort(); } });
  return { setEnabled(on) { if (!running) { go.disabled = !on; } }, run };
}
