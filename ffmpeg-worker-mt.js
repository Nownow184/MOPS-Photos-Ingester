/* Web Worker: MULTI-THREAD ffmpeg.wasm core built from ffmpeg n9.x (emscripten pthreads, libx264 core 165 r3223; see vendor/ffmpeg-n9.0.2/BUILD-NOTES.txt).
 * Needs SharedArrayBuffer => the page must be cross-origin isolated (COOP/COEP; see coi-sw.js). The default engine.
 * Each exec() runs in a FRESH module instance (ffmpeg's fftools keep global state); files live in a JS-side Map
 * and are copied in/out of the instance's MEMFS around every run. */
'use strict';
const CORE = new URLSearchParams(self.location.search).get('core');   // 'n9.0.2' (the only multi-thread core shipped)
const BASE = 'vendor/ffmpeg-' + CORE + '/';
importScripts(BASE + 'ffmpeg-core.js');   // defines createFFmpegCore (and in an em-pthread worker, becomes the pthread runtime)

if (self.name !== 'em-pthread') {
  let compiled = null;
  const files = new Map();
  const tail = [];
  function post(msg, transfer) { self.postMessage(msg, transfer || []); }
  const logLine = (m) => { m = String(m); tail.push(m); if (tail.length > 60) { tail.shift(); } post({ log: m }); };

  async function runExec(args, onLine) {
    let resolveExit; const exited = new Promise((r) => { resolveExit = r; });
    const M = await createFFmpegCore({
      noInitialRun: true,
      instantiateWasm: (imports, cb) => { WebAssembly.instantiate(compiled, imports).then((inst) => cb(inst, compiled)); return {}; },
      locateFile: (p) => (p.endsWith('.wasm') ? BASE + 'ffmpeg-core.wasm' : self.location.href),
      mainScriptUrlOrBlob: self.location.href,
      print: onLine, printErr: onLine,
      onExit: (c) => resolveExit(c),
    });
    const before = new Set(M.FS.readdir('/'));
    const joined = args.join('\u0000');
    for (const [name, data] of files) { if (joined.includes(name)) { M.FS.writeFile('/' + name, data); } }
    const t0 = performance.now();
    M.callMain(args);
    const rc = await exited;
    const dt = performance.now() - t0;
    for (const n of M.FS.readdir('/')) {
      if (before.has(n) || n === '.' || n === '..') { continue; }
      const st = M.FS.stat('/' + n);
      if (!M.FS.isFile(st.mode)) { continue; }
      const r = M.FS.readFile('/' + n);
      const c = new Uint8Array(r.byteLength); c.set(r);
      files.set(n, c);
    }
    return { rc, ms: dt };
  }

  self.onmessage = async (e) => {
    const { id, op, a } = e.data;
    try {
      let result = null; const transfer = [];
      if (op === 'init') {
        if (!self.crossOriginIsolated) { throw new Error('page is not cross-origin isolated (no SharedArrayBuffer): multi-thread ffmpeg cannot run'); }
        const resp = await fetch(BASE + 'ffmpeg-core.wasm');
        if (!resp.ok) { throw new Error('ffmpeg-core.wasm fetch failed: HTTP ' + resp.status); }
        compiled = await WebAssembly.compile(await resp.arrayBuffer());
        result = true;
      } else if (op === 'version') {
        const lines = [];
        await runExec(['-version'], (m) => lines.push(String(m)));
        result = lines;
      } else if (op === 'write') {
        files.set(a.name, a.data); result = true;
      } else if (op === 'read') {
        const r = files.get(a.name); if (!r) { throw new Error('no such file ' + a.name); }
        const c = new Uint8Array(r.byteLength); c.set(r); transfer.push(c.buffer); result = c;
      } else if (op === 'unlink') {
        files.delete(a.name); result = true;
      } else if (op === 'exec') {
        tail.length = 0;
        const r = await runExec(a.args, logLine);
        post({ log: `[ffmpeg-mt] exec took ${Math.round(r.ms)} ms (rc ${r.rc})` });
        result = { rc: r.rc, tail: tail.slice(-25) };
      } else { throw new Error('unknown op ' + op); }
      post({ id, ok: true, result }, transfer);
    } catch (err) {
      post({ id, ok: false, error: String((err && err.message) || err), tail: tail.slice(-25) });
    }
  };
}
