/* Orchestration of the broadcast encode, in the same order as the original app/encode.py:
 *   still/frame -> lossless qtrle FILL(/MATTE) .mov (ffmpeg)           [photo.py / gfx_core]
 *   encode: libx264 -avcintra-class 50 raw Annex-B H.264 (ffmpeg)       [encode._build_avci_split vcmd]
 *   in-flight byte patch (UNCHANGED avci_core._avci_stream_patch)       [Python in Pyodide]
 *   rewrap to NUT (ffmpeg), mux 8x silent PCM + MXF (ffmpeg)            [rewrap + mcmd]
 *   born-guilty gate (UNCHANGED encode._avci_gate / avci_core verify)   [Python in Pyodide]
 * Only the process plumbing differs: OS pipes become virtual-FS files.
 * This module contains no AVC-Intra byte logic.
 *
 * Backends (every method may be sync or return a Promise; all are awaited):
 *   py: { writeFile(path, u8), readFile(path) -> u8, call(fn, ...args) -> string (JSON), unlink(path) }
 *   ff: { write(name, u8), read(name) -> u8, exec(args[]) -> exit code, unlink(name) }
 */
export const FORMAT = Object.freeze({
  // Fixed, hard-coded MXF output: AVC-Intra Class 50, 1440x1080 coded / 16:9 display, 25 fps, interlaced TFF.
  // (The ffmpeg arguments themselves come from the unchanged original encode.py.)
  label: 'AVC-Intra Class 50 MXF, 1080 50i',
});

// Photo tab MP4 choice: hard-coded constants (NOT the Quantel/AVC-Intra layer: no byte patch is applied).
// H.264 8-bit, 1920x1080 interlaced 50i (25 fps, 50 fields/s, top field first like the MXF), 8000 kbps constant-ish
// (CBR-style HRD), yuv420p, bt709 limited range, faststart, no audio (the original Photo clip carries no picture audio).
export const MP4 = Object.freeze({
  label: 'H.264 MP4, 1920x1080 50i, 8000 kbps',
  // setparams stamps the colour tags on the frames themselves: with ffmpeg 9 the -color_primaries/-color_trc encoder flags alone no longer reach the
  // stream (frames leaving the scaler carry only the matrix), so the tags are also set in the filter graph.
  vfilter: 'scale=out_color_matrix=bt709:out_range=tv,fps=50,interlace=scan=tff:lowpass=0,format=yuv420p,setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv',
  encoder: ['-c:v', 'libx264', '-preset', 'veryfast', '-profile:v', 'high',
    '-b:v', '8000k', '-minrate', '8000k', '-maxrate', '8000k', '-bufsize', '8000k', '-x264-params', 'nal-hrd=cbr',
    '-flags', '+ilme+ildct', '-top', '1',
    '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-color_range', 'tv'],
  tail: ['-an', '-movflags', '+faststart', '-f', 'mp4'],
});

// The Converter's still list (shared/media_types.py IMAGE_EXTS). Pillow (+ pillow-heif) opens most of it; these are
// decoded by the wasm ffmpeg instead; these have no decoder in this browser build at all.
export const FFMPEG_STILL_EXTS = ['.dpx', '.exr', '.fits', '.qoi', '.ras', '.xwd', '.xpm', '.jp2', '.j2k', '.jpc', '.dng', '.pgx'];
export const NO_DECODER_EXTS = ['.jxl', '.hdr', '.wbmp'];
// Pillow lists these (JPEG 2000) but this Pyodide build has no jpeg2k decoder, so they take the ffmpeg route even though is_supported() says yes.
export const FFMPEG_FIRST_EXTS = ['.jp2', '.j2k', '.jpc'];
// AVIF: libheif in this build only carries the HEVC decoder (libde265), so the browser's own AVIF decoder is used.

// An error caused by the user's input (not by the ffmpeg engine): the engine must not retry these on another engine.
function userErr(message) { const e = new Error(message); e.userError = true; return e; }

// ffmpeg >= 8 only. The command-line deltas the CURRENT MOPS Converter (v1.3.20.31: converter/formats.py,
// shared/avci_mxf.py _avci_nut_rewrap_split) applies on top of the older encode.py this page carries unchanged
// (encode.py and the byte layer are NOT edited; these three changes are made here, on the argument lists it built):
//  1. no `-top 1` (ffmpeg 9 rejects it: "Codec AVOption top is not a encoding option"),
//  2. NUT rewrap with `-bsf:v setts=pts=N*DURATION:dts=N*DURATION`,
//  3. explicit `-r <rate>` on the MXF output ("ffmpeg 8+ infers 50 fps from the NUT packet duration").
// Plus the thread count: encode.py asks for os.cpu_count() (1 inside Pyodide); the multi-thread engine uses the real thread count.
function modernizeCommands(cmds, log, threads) {
  const i = cmds.vcmd.indexOf('-top');
  if (i >= 0) { cmds.vcmd.splice(i, 2); }
  const j = cmds.rewrap.indexOf('-c');
  if (j >= 0 && !cmds.rewrap.includes('-bsf:v')) { cmds.rewrap.splice(j + 2, 0, '-bsf:v', 'setts=pts=N*DURATION:dts=N*DURATION'); }
  const rIdx = cmds.rewrap.indexOf('-r');
  const rate = rIdx >= 0 ? cmds.rewrap[rIdx + 1] : '25';
  let f = -1; cmds.mux.forEach((a, k) => { if (a === '-f') { f = k; } });
  if (f >= 0 && !(cmds.mux[f - 2] === '-r')) { cmds.mux.splice(f, 0, '-r', rate); }
  if (threads > 1) {
    for (const flag of ['-threads', '-filter_threads', '-filter_complex_threads']) {
      const k = cmds.vcmd.indexOf(flag);
      if (k >= 0) { cmds.vcmd[k + 1] = String(threads); }
    }
  }
  log('[engine] ffmpeg>=8 command deltas applied: no -top, setts bsf on rewrap, -r ' + rate + ' on mux output, threads ' + (threads > 1 ? threads : 'unchanged'));
}

function hex(u8) { return Array.from(u8, (b) => b.toString(16).padStart(2, '0')).join(''); }

export async function runJob({ kind, format, py, ff, input, prefix, title, onStage, onLog }) {
  const stage = onStage || (() => {});
  const log = onLog || (() => {});
  const J = (s) => JSON.parse(s);

  // ---- stage 1: bring the picture to raw frames with the original Python ----
  stage('prepare', 'Preparing the picture');
  let prep;
  if (kind === 'photo') {
    // Which decoder? Pillow (+ pillow-heif for HEIC/HEIF/AVIF) through the unchanged photo.py, as the original; stills
    // Pillow cannot open but ffmpeg can (the Converter decodes those with ffmpeg) are converted to PNG by the wasm ffmpeg first.
    let { filename, bytes } = input;
    const dot = filename.lastIndexOf('.');
    let ext = dot >= 0 ? filename.slice(dot).toLowerCase() : '';
    // A picture above the pixel budget is scaled down BEFORE it reaches Pyodide / ffmpeg (the output is 1920x1080; the Converter's canvas needs at most
    // 1920 x Canvas quality (3.0) = 5760 px wide, so 32 MP loses nothing). The browser decodes and resizes it outside wasm memory, EXIF orientation applied.
    const pxBudget = (input.shrinkPixels || 32e6);
    if (input.dims && input.dims[0] * input.dims[1] > pxBudget && ['.jpg', '.jpeg', '.jfif', '.png', '.bmp', '.webp', '.avif', '.ico'].includes(ext)
        && typeof createImageBitmap === 'function' && typeof OffscreenCanvas === 'function') {
      const [w0, h0] = input.dims;
      const k = Math.sqrt(pxBudget / (w0 * h0));
      const tw = Math.max(1, Math.floor(w0 * k)), th = Math.max(1, Math.floor(h0 * k));
      stage('prepare', `Resizing the ${(w0 * h0 / 1e6).toFixed(1)} MP picture`);
      const bmp = await createImageBitmap(new Blob([bytes]), { resizeWidth: tw, resizeHeight: th, resizeQuality: 'high' });
      const cv = new OffscreenCanvas(bmp.width, bmp.height);
      cv.getContext('2d').drawImage(bmp, 0, 0);
      const ow = bmp.width, oh = bmp.height;
      bmp.close();
      bytes = new Uint8Array(await (await cv.convertToBlob({ type: 'image/png' })).arrayBuffer());
      filename = filename.slice(0, dot) + '.png'; ext = '.png';
      stage('note', `Picture is ${(w0 * h0 / 1e6).toFixed(1)} MP: resized to ${ow}x${oh} for the browser (the output is 1920x1080 anyway)`);
      log(`[decode] ${w0}x${h0} -> ${ow}x${oh} by the browser (resizeQuality high), PNG ${(bytes.length / 1048576).toFixed(1)} MB`);
    }
    const sup = J(await py.call('photo_support', filename));
    log(`[decode] ${filename}: ${sup.ok ? 'Pillow' + (sup.heif && /\.(heic|heif|avif)$/.test(ext) ? ' + pillow-heif (libheif)' : '') : 'not a Pillow format'}`);
    if (!sup.ok || FFMPEG_FIRST_EXTS.includes(ext)) {
      if (ext === '.avif' && typeof createImageBitmap === 'function' && typeof OffscreenCanvas === 'function') {
        stage('decode', 'Decoding AVIF with the browser');
        const bmp = await createImageBitmap(new Blob([bytes]));       // applies the file's own rotation
        const cv = new OffscreenCanvas(bmp.width, bmp.height);
        cv.getContext('2d').drawImage(bmp, 0, 0);
        bmp.close();
        bytes = new Uint8Array(await (await cv.convertToBlob({ type: 'image/png' })).arrayBuffer());
        filename = filename.slice(0, filename.length - ext.length) + '.png';
        log('[decode] AVIF decoded by the browser (libheif here has no AV1 decoder)');
      } else if (FFMPEG_STILL_EXTS.includes(ext) || FFMPEG_FIRST_EXTS.includes(ext)) {
        if (ext === '.exr' && ff.modern) { throw userErr('EXR pictures cannot be read here. Convert the picture to PNG or TIFF first.'); }
        stage('decode', 'Decoding the picture');
        await ff.write('still_in' + ext, bytes);
        const rc0 = await ff.exec(['-hide_banner', '-loglevel', 'error', '-i', 'still_in' + ext, '-frames:v', '1', '-pix_fmt', 'rgba', 'still_out.png']);
        await ff.unlink('still_in' + ext);
        if (rc0 !== 0) { throw userErr(`${filename}: ffmpeg could not decode this picture.`); }
        bytes = await ff.read('still_out.png');
        await ff.unlink('still_out.png');
        filename = filename.slice(0, filename.length - ext.length) + '.png';
      } else if (NO_DECODER_EXTS.includes(ext)) {
        throw userErr(`${ext} stills cannot be decoded in the browser (no decoder in this build). Convert it to PNG or JPEG first.`);
      } else {
        throw userErr(`${ext || '(no extension)'} is not an image format this page accepts.`);
      }
      stage('prepare', 'Preparing the picture');
    }
    // The Converter route: the picture is decoded to raw pixels here and ffmpeg builds the clip with the Converter's own graph
    // (py/web_still.py = verbatim Converter source; the options are the Picture Mode options of the page).
    await py.writeFile('/work/upload.bin', bytes);
    stage('prepare', 'Decoding the picture');
    const dec = J(await py.call('still_decode', filename));
    for (const l of dec.log) { log('[py] ' + l); }
    if (dec.reduced) {
      stage('note', `Picture is ${(dec.reduced.from[0] * dec.reduced.from[1] / 1e6).toFixed(1)} MP: resized to ${dec.reduced.to[0]}x${dec.reduced.to[1]} for the browser (the output is 1920x1080 anyway)`);
    }
    await ff.write('still.rgb', await py.readFile('/work/still.raw'));
    await py.unlink('/work/still.raw');
    const popts = Object.assign({}, input.options || {});
    let alphaBox = null;
    if (dec.has_alpha && popts.pic_alpha_crop !== false) {          // the Converter's _detect_alpha_bbox run, same ffmpeg command
      stage('prepare', 'Looking for a transparent border');
      await ff.exec(['-hide_banner', '-f', 'rawvideo', '-pix_fmt', 'rgba', '-s', `${dec.w}x${dec.h}`, '-i', 'still.rgb',
        '-vf', 'alphaextract,cropdetect=limit=16:round=2:skip=0', '-frames:v', '1', '-f', 'null', '-']);
      const lines = (ff.lastTail || []).join('\n');
      const all = [...lines.matchAll(/crop=(\d+):(\d+):(\d+):(\d+)/g)];
      if (all.length) { const m = all[all.length - 1]; alphaBox = [+m[1], +m[2], +m[3], +m[4]]; }
    }
    let barsBox = null;
    const needBars = ['AutoFast', 'AutoShadow'].includes(popts.curtain) || ['Fit', 'Fill'].includes(popts.auto_crop);
    if (needBars) {                                                  // the Converter's black-bar scan (same downscale, same analysis)
      stage('prepare', 'Looking for black bars');
      const bspec = JSON.stringify({ ext: ext || '.png', width: dec.w, height: dec.h, pix: dec.pix });
      const req = J(await py.call('still_bar_request', bspec));
      const rc0 = await ff.exec(req.ffmpeg_args);
      if (rc0 !== 0) { throw new Error(`black-bar scan failed (exit ${rc0})`); }
      const raw = await ff.read(req.output_name);       // left in the worker's in-memory FS; the worker ends with the job
      await py.writeFile('/work/bars.raw', raw);
      barsBox = J(await py.call('still_bar_result', bspec));
      for (const l of barsBox.log) { log('[bars] ' + l); }
      barsBox = barsBox.box;
    }
    stage('prepare', 'Building the picture graph');
    const spec = { ext: ext || '.png', width: dec.cw || dec.w, height: dec.ch || dec.h, feed_width: dec.w, feed_height: dec.h, pix: dec.pix, has_alpha: dec.has_alpha, alpha_bbox: alphaBox, bars_box: barsBox,
      opts: popts, target: format === 'mp4' ? 'mp4' : 'mxf' };
    prep = J(await py.call('still_plan', JSON.stringify(spec), prefix, title, dec.stem));
    for (const n of prep.plan.notes || []) { log('[plan] ' + n); }
    log(`[plan] ${prep.plan.frames} frames, ${prep.plan.seconds} s, zoom canvas ${JSON.stringify(prep.plan.canvas)}, mode ${popts.pic_mode}`);
  } else if (kind === 'credit') {
    await py.writeFile('/work/credit_rgba.bin', input.rgba);
    prep = J(await py.call('credit_prepare', input.handle, prefix, title));
  } else {
    throw new Error('unknown job kind ' + kind);
  }
  for (const l of prep.log) { log('[py] ' + l); }

  // ---- Photo MP4 choice: one ffmpeg run from the same fitted frame; no AVC-Intra byte layer ----
  if (kind === 'photo' && format === 'mp4') {
    const part = prep.parts[0];
    stage('mp4', `Encoding the MP4, ${part.plan.frames / 25} s`);
    const enc = MP4.encoder.slice();
    if (ff.modern) { const ti = enc.indexOf('-top'); if (ti >= 0) { enc.splice(ti, 2); } }   // ffmpeg >= 8 rejects -top (tff comes from the interlace filter)
    // The picture graph is the Converter's (1920x1080, range pins pc:pc, BT.709); the MP4 tail converts full range to the limited range
    // players expect BEFORE the fields are woven, then tags the colours.
    let g = part.plan.vfilter_browser;
    if (!g.includes(',fps=50,interlace=') || !g.endsWith('[out]')) { throw new Error('unexpected picture graph for MP4'); }
    g = g.replace(',fps=50,interlace=', ',scale=in_range=pc:out_range=tv:in_color_matrix=bt709:out_color_matrix=bt709,fps=50,interlace=');
    g = g.slice(0, -'[out]'.length) + ',format=yuv420p,setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv[out]';
    const args = ['-hide_banner', '-loglevel', 'error', ...part.plan.input_args_browser, '-i', part.mov,
      '-filter_complex', g, '-map', '[out]', ...enc, ...MP4.tail, 'out.mp4'];
    log('[ffmpeg] ' + args.join(' '));
    const rc = await ff.exec(args);
    if (rc !== 0) { throw new Error(`MP4 encode failed (exit ${rc})`); }
    await ff.unlink(part.mov);
    const bytes = await ff.read('out.mp4');
    await ff.unlink('out.mp4');
    stage('done', 'Done');
    return { base: prep.base, outputs: [{ label: 'MP4', name: `${prep.base}.mp4`, ok: true, stamped: false,
                                         message: MP4.label, bytes, duration: part.n_frames / part.fps, uidSeed: '' }] };
  }

  // one seed per job, shared by FILL and MATTE (as encode_parts does with os.urandom(32))
  const seed = new Uint8Array(32);
  crypto.getRandomValues(seed);
  // Test hook only (set by the verification harness before the page script runs): pin the seed so a run can be compared byte for byte
  // with a reference made by the Converter with the same seed. Not reachable from the page UI or the URL.
  const pin = globalThis.__mopsTestSeed;
  if (typeof pin === 'string' && /^[0-9a-f]{64}$/i.test(pin)) { for (let i = 0; i < 32; i++) { seed[i] = parseInt(pin.slice(2 * i, 2 * i + 2), 16); } }
  const seedHex = hex(seed);

  const outputs = [];
  let idx = 0;
  for (const part of prep.parts) {
    idx += 1;
    const tag = `${part.label} (${idx}/${prep.parts.length})`;
    const pj = JSON.stringify(part);

    let rc = 0;
    if (part.kind !== 'still') {
      // ---- qtrle intermediate (Credit) ----
      stage('qtrle', `${tag}: lossless intermediate`);
      await ff.write(part.raw, await py.readFile(part.rawpath));
      await py.unlink(part.rawpath);
      const qargs = J(await py.call('qtrle_args', pj));
      log('[ffmpeg] ' + qargs.join(' '));
      rc = await ff.exec(qargs);
      if (rc !== 0) { throw new Error(`qtrle intermediate failed (exit ${rc})`); }
      await ff.unlink(part.raw);
    }

    // ---- original command lines (encode.py), pipes retargeted to files ----
    const cmds = J(await py.call('build_commands', pj));
    for (const l of cmds.log) { log('[py] ' + l); }
    if (ff.modern) { modernizeCommands(cmds, log, ff.threads); }
    log('CMD(enc): ' + cmds.orig.enc.join(' '));
    log('CMD(rewrap): ' + cmds.orig.rewrap.join(' '));
    log('CMD(mux): ' + cmds.orig.mux.join(' '));

    stage('encode', `${tag}: encoding, ${part.n_frames / (part.fps || 25)} s`);
    rc = await ff.exec(cmds.vcmd);
    if (rc !== 0) { throw new Error(`AVC-I encode failed (exit ${rc})`); }
    const h264 = await ff.read('enc.h264');
    await ff.unlink('enc.h264'); await ff.unlink(part.mov);
    await py.writeFile('/work/enc.h264', h264);

    stage('patch', `${tag}: finishing the stream`);
    const plen = await py.call('patch_stream', seedHex);
    log(`[AVC-I] stream patched, ${plen} bytes`);
    await py.unlink('/work/enc.h264');
    const patched = await py.readFile('/work/patched.h264');
    await py.unlink('/work/patched.h264');
    await ff.write('patched.h264', patched);

    stage('mux', `${tag}: writing the MXF`);
    rc = await ff.exec(cmds.rewrap);
    if (rc !== 0) { throw new Error(`NUT rewrap failed (exit ${rc})`); }
    await ff.unlink('patched.h264');
    rc = await ff.exec(cmds.mux);
    if (rc !== 0) { throw new Error(`MXF mux failed (exit ${rc})`); }
    await ff.unlink('mid.nut');
    const mxf = await ff.read('out.mxf');
    await ff.unlink('out.mxf');

    // ---- born-guilty gate: file lives at its stamped name until verified ----
    stage('gate', `${tag}: checking the file`);
    await py.writeFile(cmds.stamped, mxf);
    const g = J(await py.call('gate', cmds.stamped, cmds.clean));
    for (const l of g.log) { log('[py] ' + l); }
    await py.unlink('/work/out/' + g.name);
    outputs.push({ label: part.label, name: g.name, ok: g.ok, stamped: g.stamped, message: g.msg,
                   bytes: mxf, duration: cmds.duration, uidSeed: seedHex });
  }
  stage('done', 'Done');
  return { base: prep.base, outputs };
}
