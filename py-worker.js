/* Module Web Worker: Pyodide 314.0.8 (CPython 3.14, Pillow 12.2.0) running the ORIGINAL
 * app/photo.py and app/encode.py (byte-identical copies in py/app/) on top of an AVC-Intra byte layer file.
 * Everything is loaded from this site (vendor/pyodide/); no CDN. */
import { loadPyodide } from './vendor/pyodide/pyodide.mjs';

let pyo = null;
// WHICH AVC-INTRA BYTE LAYER THE SITE USES. This single line is the switch; the chosen file is installed as app/avci_core.py in the
// virtual file system (encode.py imports it by that name, unmodified).
//   'app/avci_core_converter_1_3_20_31.py' = MOPS Converter v1.3.20.31 (verbatim source text, see README)
//   'app/avci_core.py'                     = the earlier lift from MOPS GFX Web (byte-identical to its source)
const AVCI_CORE_FILE = 'app/avci_core_converter_1_3_20_31.py';
const PY_FILES = ['app/__init__.py', 'app/photo.py', 'app/encode.py', 'app/gfx_core.py', 'web_glue.py', 'web_still.py'];
function post(msg, transfer) { self.postMessage(msg, transfer || []); }

function pyError(err) {
  const s = String((err && err.message) || err);
  const lines = s.trim().split('\n').filter(Boolean);
  return lines[lines.length - 1] || s;
}

self.onmessage = async (e) => {
  const { id, op, a } = e.data;
  try {
    let result = null;
    const transfer = [];
    if (op === 'init') {
      pyo = await loadPyodide({
        indexURL: new URL('./vendor/pyodide/', self.location.href).href,
        stdout: (s) => post({ log: '[py stdout] ' + s }),
        stderr: (s) => post({ log: '[py stderr] ' + s }),
      });
      await pyo.loadPackage(['pillow', 'pillow-heif']);
      try { pyo.FS.mkdirTree('/py/app'); } catch (err) { /* exists */ }
      for (const f of PY_FILES) {
        const r = await fetch('py/' + f);
        if (!r.ok) { throw new Error('missing ' + f); }
        pyo.FS.writeFile('/py/' + f, new Uint8Array(await r.arrayBuffer()));
      }
      const rc = await fetch('py/' + AVCI_CORE_FILE);
      if (!rc.ok) { throw new Error('missing ' + AVCI_CORE_FILE); }
      pyo.FS.writeFile('/py/app/avci_core.py', new Uint8Array(await rc.arrayBuffer()));
      pyo.runPython('import sys\nsys.path.insert(0, "/py")\nimport web_glue');
      result = pyo.runPython('import sys, PIL\nf"Python {sys.version.split()[0]}, Pillow {PIL.__version__}"');
    } else if (op === 'writeFile') {
      const dir = a.path.replace(/\/[^/]*$/, '');
      if (dir) { try { pyo.FS.mkdirTree(dir); } catch (err) { /* exists */ } }
      pyo.FS.writeFile(a.path, a.data);
      result = true;
    } else if (op === 'readFile') {
      const r = pyo.FS.readFile(a.path);
      const c = new Uint8Array(r.byteLength); c.set(r);
      transfer.push(c.buffer);
      result = c;
    } else if (op === 'unlink') {
      try { pyo.FS.unlink(a.path); } catch (err) { /* gone */ }
      result = true;
    } else if (op === 'call') {
      pyo.globals.set('_a', JSON.stringify(a.args));
      result = pyo.runPython('import json, web_glue\nstr(web_glue.' + a.fn + '(*json.loads(_a)))');
    } else {
      throw new Error('unknown op ' + op);
    }
    post({ id, ok: true, result }, transfer);
  } catch (err) {
    post({ id, ok: false, error: pyError(err) });
  }
};
