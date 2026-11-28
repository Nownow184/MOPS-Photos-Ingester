/* Web Worker: single-thread ffmpeg.wasm core (ffmpeg 5.1.4, libx264, mxf, qtrle).
 * Same core files the MOPS Extractor browser extension ships (vendor/ffmpeg/).
 * Loaded from this site only; no network requests other than the two vendor files. */
'use strict';
importScripts('vendor/ffmpeg/ffmpeg-core.js');   // defines createFFmpegCore

let core = null;
const tail = [];

function post(msg, transfer) { self.postMessage(msg, transfer || []); }

self.onmessage = async (e) => {
  const { id, op, a } = e.data;
  try {
    let result = null;
    const transfer = [];
    if (op === 'init') {
      const resp = await fetch('vendor/ffmpeg/ffmpeg-core.wasm');
      if (!resp.ok) { throw new Error('ffmpeg-core.wasm fetch failed: HTTP ' + resp.status); }
      const wasmBinary = await resp.arrayBuffer();
      core = await createFFmpegCore({ wasmBinary });
      core.setLogger((o) => {
        const m = String(o.message);
        tail.push(m); if (tail.length > 60) { tail.shift(); }
        post({ log: m });
      });
      core.setProgress((p) => post({ progress: p.progress }));
      result = true;
    } else if (op === 'version') {
      const lines = [];
      core.setLogger((o) => lines.push(String(o.message)));
      core.reset(); core.exec('-version');
      core.setLogger((o) => { const m = String(o.message); tail.push(m); if (tail.length > 60) { tail.shift(); } post({ log: m }); });
      result = lines;
    } else if (op === 'write') {
      core.FS.writeFile(a.name, a.data);
      result = true;
    } else if (op === 'read') {
      const r = core.FS.readFile(a.name);
      const c = new Uint8Array(r.byteLength); c.set(r);   // detach from the wasm heap
      transfer.push(c.buffer);
      result = c;
    } else if (op === 'unlink') {
      try { core.FS.unlink(a.name); } catch (err) { /* already gone */ }
      result = true;
    } else if (op === 'exec') {
      tail.length = 0;
      core.reset();
      const rc = core.exec(...a.args);
      result = { rc, tail: tail.slice(-25) };
    } else {
      throw new Error('unknown op ' + op);
    }
    post({ id, ok: true, result }, transfer);
  } catch (err) {
    post({ id, ok: false, error: String((err && err.message) || err), tail: tail.slice(-25) });
  }
};
