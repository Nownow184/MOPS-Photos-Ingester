# GFX web: Credit and Photo to broadcast files, all in the browser

A static site (plain files, no server, no build step, no CDN, no analytics). Everything runs in
the visitor's browser; the only network requests are this site's own files.

**Needs http(s), not `file://`** (module Web Workers, wasm and a service worker are used). GitHub Pages works as is, also under a
sub-path such as `/MOPS-Photos-Ingester/` (every URL in the page is relative).

## Engines: ffmpeg 9.0.2 multi-thread (default) and a 5.1.4 fallback

| | Default | Fallback |
|---|---|---|
| ffmpeg | **n9.0.2**, multi-thread WebAssembly (`vendor/ffmpeg-n9.0.2/`, x264 core 165 r3223) | 5.1.4, single thread (`vendor/ffmpeg/`) |
| Needs | SharedArrayBuffer = a cross-origin-isolated page, at least 2 hardware threads | nothing special |
| Speed (test PC) | Photo MXF, default 12 s clip with Ken Burns zoom: about 31-37 s; Credit MXF pair about 15 s | Photo default clip about 60 s (same options and graph); Credit about 45 s |
| Output | Credit: every NAL unit identical to the Converter's own output in our tests (same ffmpeg and x264 version); Photo: see below | picture data differs from the Converter's |
| First visit downloads | about 35 MB | about 47 MB |

* **Cross-origin isolation on a static host.** GitHub Pages cannot send the COOP/COEP headers SharedArrayBuffer needs, so `coi-sw.js` (a small
  service worker, registered with a relative URL, scope = the folder of the page) adds them. On the very first visit the page registers it and
  **reloads once** to become isolated (guarded by a timestamp in `sessionStorage`, so it can never loop). After that the engine line shows the
  multi-thread engine.
* **Automatic fallback.** If isolation is not available (service worker blocked or failing, private mode, too few threads) or if the multi-thread
  engine fails at run time (for example the core cannot load), the page switches to the 5.1.4 engine with its old command lines and says so in a
  one-line "Engine:" notice next to each output; for 5.1.4 the notice states that picture data differs from the Converter's.
* **Command lines.** `py/app/encode.py` (an older lift, unmodified) builds the ffmpeg argument lists; `pipeline.js` applies the three changes the current
  Converter makes for ffmpeg 8/9 on top of them: no `-top 1`, a `-bsf:v setts=pts=N*DURATION:dts=N*DURATION` on the NUT rewrap, and an explicit
  `-r 25` on the MXF output; the multi-thread engine also uses the real thread count instead of the 1 that Pyodide reports.
  The thread count does not change the output: a 16-thread and a 2-thread run differed only in per-run data (UID seed, package UMIDs).
* **Filter graphs (glue only).** `py/web_glue.py` replaces the `filter_complex` that the old `encode.py` would build:
  Credit clips use the Converter's own graph (BT.709 matrix pins on every scale, range preserved, `setparams=colorspace=bt709`, no tv-to-pc expansion);
  Photo clips use the Converter's own picture graph (see "Photo options" below). `encode.py`, `photo.py` and the byte layer are untouched.

## Compared with the MOPS Converter v1.3.20.31's own output (NAL level, 200 frames)

Reference files were made by the Converter's real code (headless, its ffmpeg 9.0.2, same UID seed). Compared per NAL type (AUD 9, SPS 7, PPS 8, SEI 6 incl. the
identity/padding SEI, slices 5), the 9728-byte patched picture header, the MXF header partition, descriptors and index, and the audio essence.

* **Credit FILL and MATTE** (same input frame): AUD, SPS, PPS, SEI, slices, the 9728-byte header, audio, descriptors, index and footer are identical in 200/200 frames.
  Only run-specific data differs (UMIDs, instance UIDs, the 35-byte 385M system-item time stamp). The canvas render itself is not the Converter's picture: it uses a generic
  font (about 35.6 dB PSNR on the encoder input against the Converter's own render, text glyph shapes only).
* **Photo** (the Converter's still route, default options, 12 s Ken Burns, 300 frames; then four more option sets): AUD, SPS, PPS, SEI (including the identity SEI #0/#1), the
  9728-byte picture header and the audio essence are identical in 300/300 frames in every set tested; the **slice NAL units are not bit-identical** (0 of 3000 in every set). Measured
  decoded-picture PSNR against the Converter's own MXF (same option set, same source, same UID seed): 50-57 dB (default 16:9 56.9, default 4:3 50.5, zoom 0 49.6,
  Standard 10 s 50.5, Shadow with changed blur/dark/zoom 50.4, news-super 250 px 54.6). Why: the Converter's ffmpeg runs native swscale (SIMD) while the wasm core runs the C
  code (the two do not produce identical pixels for any scaler flag combination I tried), and for JPEG input the Pyodide Pillow (libjpeg 9) decodes slightly differently from
  the native decoder (about 13.6 % of samples, max 50). The graph itself is the Converter's: 37 of 37 option sets give the identical `-filter_complex` and input options.
  Credit slices ARE identical (see above). **Nothing here is validated for air.**
* **MP4 colour tags.** ffmpeg 9 no longer carries the `-color_primaries/-color_trc` encoder flags into the stream, so the MP4 filter graph ends with
  `setparams` and the file carries bt709/bt709/bt709 (checked with ffprobe) on both engines.

## NOT PLAYOUT-TESTED

The MXF files are AVC-Intra Class 50 (1080 50i) produced by an **in-browser ffmpeg build** (ffmpeg.wasm
core = ffmpeg **9.0.2** multi-thread by default, **5.1.4** single-thread as fallback; x264) plus the Converter's AVC-Intra byte layer, run unchanged in Python.
They have **not** been played out on a broadcast server. Do not air a file from this page before a real
playout test from the playout server's own input. The original service pins **ffmpeg 6.1.3** and its README
records that different ffmpeg versions produced different bytes; this page is a different ffmpeg, so the
picture payload bytes are not the original's. The same notice is shown on the page.

## Tabs

* **CREDIT**: platform / link / style / corner (`credit.js`, a JS canvas port of the Converter's `_sc_*`
  renderer, aligned with MOPS Converter v1.3.20.31). Two buttons:
  * **Download PNG**: ONE transparent RGBA 1920x1080 PNG (the FILL). No matte PNG.
  * **Download MXF**: one click builds and downloads **both** `PREFIX TITLE CREDIT FILL.mxf` and
    `... CREDIT MATTE.mxf` (FILL composited over black, MATTE from the alpha, 8 s, one frame held at 50 fps,
    as `_sc_render_fill_matte` does). The two downloads are triggered 0.8 s apart; a browser may ask
    permission for "multiple downloads" once (small "save again" links are shown as a fallback).
* **Photo**: choose an image; a two-way output choice, **MXF** or **MP4**:
  * **MXF**: AVC-Intra Class 50, 1080 50i, with the AVC-Intra byte layer, named `PREFIX TITLE PHOTO FILL.mxf`
    (plus `... MATTE.mxf` only if the picture carries real transparency, as the original does).
  * **MP4**: plain H.264 for the web/transmission, 1920x1080 interlaced 50i (25 fps, 50 fields/s, top field
    first like the MXF), 8000 kbps CBR-style, yuv420p, bt709, faststart, no audio. Hard-coded constants in
    `pipeline.js`; no AVC-Intra byte layer is applied to it.

  The Photo tab carries the Converter's still-picture options (below). The output format is fixed (MXF: AVC-Intra Class 50, 1080 50i, 1440x1080 raster;
  MP4: 1920x1080 50i, 8000 kbps). Credit has no options.
The Prefix (default GFX) and Title fields only name the files, as in the original.

## Photo options (MOPS Converter v1.3.20.31, "Picture Mode (for image files)")

Same labels, defaults, ranges and help texts as the Converter; the behaviour comes from the Converter's own code (`py/web_still.py` = verbatim Converter source,
see below), not from a re-implementation. The picture is decoded in the browser, written to the ffmpeg file system and the Converter's filter graph builds the clip.

| Option (label) | Default | Range / values | What it does |
|---|---|---|---|
| Mode | Fast (moving bg) | Fast, Standard (curtain), Shadow (slow), Fast Shadow (moving bg), Source (no zoom) | how a non-16:9 picture is placed: blurred/darkened copy of itself behind it (curtain) in four styles. A 16:9 picture fills the frame. On the AVC-I 50 raster the Converter has no separate Source branch: "Source" behaves like Shadow with zoom (a Converter quirk, reproduced as is) |
| Background blur | 15 | 0-40 | blur of the curtain background (0 still blurs with radius 1, as the Converter does) |
| Background dark | -0.08 | -0.50 to 0.00, step 0.01 | brightness of the curtain background (-0.5 = very dark) |
| Duration (sec) | 12 | 1-120 | clip length |
| Zoom speed | 0.15 | 0-0.50, step 0.01 | Ken Burns zoom-in over the clip (0 = static) |
| Canvas quality | 2.0 | 1.2-3.0, step 0.1; the minimum rises with zoom speed x duration (as in the Converter) | size of the working canvas for the zoom (lower = faster, higher = smoother) |
| Auto-crop transparent border | on | on/off | removes transparent padding of PNG/WEBP before processing (same ffmpeg `cropdetect` run as the Converter) |
| Reserve bottom for news super + Height (px) | off, 200 | 80-400, step 10 | photo sits in the upper frame, top-anchored |

* MXF and MP4 both follow these options. MP4 uses the same picture graph, then a limited-range 1920x1080 50i H.264 8000 kbps encode (self-consistent; there is no Converter MP4 reference to compare with).
* The Converter's Processing-tab options that also reach stills (Curtain None/Fast/Shadow/Auto-Detect, Crop Mode, Anti-flicker) are not on this page yet; the Converter's defaults for them apply
  (Curtain None, Crop Mode Off, Anti-flicker Off).
* Clip length and memory: a 12 s clip with zoom builds a 3840x2160 canvas; peak browser memory measured 2.4 GB (16:9 default) to 3.1 GB (12 MP 4:3). Very long durations with maximum canvas quality can exceed the
  browser's wasm memory; the page then shows a friendly message and the settings can be lowered (shorter duration, lower Canvas quality or Zoom speed).
* EXIF: JPEG orientation is applied (the graph is built from the coded size, like the Converter); HEIC rotation is applied by libheif.
* The 5.1.4 fallback accepts all of these options (same graph; default 12 s clip about 60 s, peak 2.1 GB, gate PASS); its picture data differs more from the Converter's, as the engine notice on the page says. Not every option combination was run on the fallback.

## What runs where

| Step | Where | Code |
|---|---|---|
| Image decode (`photo._load_oriented`), the Converter's picture graph (`py/web_still.py`) | Pyodide 314.0.8 (CPython 3.14, Pillow **12.2.0**, the original's pinned version) in a Web Worker | `py/app/photo.py` (byte-identical copy, used for decode/EXIF/alpha) and `py/web_still.py` (88 verbatim source segments of the Converter's `build_picture_filter` and helpers, plus glue that replays `engine_file_impl` / `build_mxf_command`; Converter code is not retyped) |
| Lossless qtrle intermediate; libx264 AVC-Intra encode; NUT rewrap; MXF mux with 8 silent PCM tracks; MP4 encode | ffmpeg.wasm (9.0.2 multi-thread, or the 5.1.4 fallback) in a Web Worker | the **same ffmpeg argument lists** as the original, built by the original `py/app/encode.py` (byte-identical copy) |
| AVC-Intra server byte patch (`_avci_stream_patch`, identity SEI, SPS/PPS, UID window) | Pyodide | **MOPS Converter v1.3.20.31** byte layer, `py/app/avci_core_converter_1_3_20_31.py`: verbatim source text of the Converter's `shared/avci_mxf.py` and `converter/avci_mxf.py`, never edited or re-implemented (see below) |
| Born-guilty header gate (`_avci_gate`, the Converter's structural `_avci_verify_header`, stamped file name) | Pyodide | original `encode.py` + the Converter byte layer above |
| Credit frame render | main thread canvas | `credit.js` |

Only process plumbing differs from the original: OS pipes between the ffmpeg processes become virtual-FS
files (`enc.h264`, `patched.h264`, `mid.nut`), and the single still frame is looped with `-stream_loop`
instead of being written n times to stdin. `py/web_glue.py` (new, not frozen) is the glue and contains no
AVC-Intra byte logic; `py/app/gfx_core.py` is a small shim for the three names photo/encode import.
A file that fails its own header check keeps the `! ERROR - PLAYOUT SERVER TEST REQUIRED ! ` prefix and the
page shows a red banner.

## Which AVC-Intra byte layer (switch)

The site runs the byte layer of **MOPS Converter v1.3.20.31** (27 Nov 2026), switched to at the user's request. It is **not
validated for air**: only a playout test from the sQ Record Play port can confirm any file.

* `py/app/avci_core_converter_1_3_20_31.py` = a short shim header (imports and the `FFMPEG_EXE`/`FFPROBE_EXE` names the Converter's
  namespace normally supplies) + VERBATIM bytes of the Converter's `shared/avci_mxf.py` (sha256
  `6f3a71cdfd98826830963671d3c5afe9a3234de4a165a9e8dbbabacdf42c9160`) and `converter/avci_mxf.py`
  (`3325f596935648ab5bac3ded04d8e7ec068eed8f759060bacdc7f7e00a993ea2`), plus verbatim copies of `_CP_SYS_KEY`, `_CP_PMD_PREF14`,
  `_CP_FILL13`, `_cp_read_ber` (Converter `shared/cut_points.py`) and `_rename_output_retry` (`shared/naming.py`) that the verifier calls.
  Module sha256 `7623291e6f3958b71449f97b0e2ab518278b912fa84e30e59949f32bf2b2b5a4`.
* Function text hashes are equal in the Converter and in the site file, e.g. `_avci_stream_patch`
  `0684b69f8f1a97cb7affab723eec9f77219ae07f12ca62ac02aa9576474fb0ad`, `_avci_verify_header`
  `30047815b4b1ad63150c04da04365432bf484b7e80e3b946ccd8019b5955d65c`, `_avci_walk_verify`
  `8253f3cf647013ebf47e475eb5d5e8522d09dce048dd5aadd9aa4fad5e7f49b2`.
* The frozen constants (`_AVCI_V8_BLOB_B64`, `_AVCI_PATCH_HEADER` 9728 B, `_AVCI_SRV_SEI1`, SPS/PPS/AUD, `_AVCI_SC`, UID window, prefix,
  MXF keys) are identical to the earlier GFX Web layer (AST and run-time byte hashes).
* The only functional difference in the stream patch is one line: `_avci_stream_patch` now drops an access unit that holds only NAL
  types 6-9 instead of writing it through (no effect on the ffmpeg.wasm stream, which has a slice in every unit). The verifier is the
  Converter's structural MXF walk instead of the mmap scan; the stamp/strip helpers gained rename retries.
* In the browser, `_is_avci50_file()` cannot run ffprobe (no processes), so it returns "could not identify the video"; `encode.py` only
  logs that result and does not gate on it. Everything else runs unchanged on the in-memory file system.
* **To switch back to the earlier GFX Web lift:** in `py-worker.js` change the one line
  `const AVCI_CORE_FILE = 'app/avci_core_converter_1_3_20_31.py';` to `'app/avci_core.py'`. That file (sha256
  `a85980cf14b39c36ffffa9ed70ce285c1f957d6eafd28c5b8f63b41f2a787e83`) is byte-identical to the GFX Web original and is still shipped
  untouched. The chosen file is installed as `app/avci_core.py` in the virtual file system, the name `encode.py` imports.

## Accepted still types (same list as the MOPS Converter v1.3.20.31, `IMAGE_EXTS`; GIF is a video type there and is not accepted)

* Pillow 12.2.0 / pillow-heif through the unchanged `photo.py`: jpg jpeg jfif png bmp tif tiff webp tga ico psd pcx sgi qoi fits
  ppm pgm pbm pnm pam **heic heif**.
* **avif**: decoded by the browser's own AVIF decoder (libheif here has no AV1), then handed to `photo.py` as PNG.
* dpx xwd xpm ras jp2 j2k jpc dng pgx (and exr only with the 5.1.4 core, see Limits): decoded to PNG by the wasm ffmpeg first (as the Converter uses ffmpeg for stills);
  jp2/j2k/jpc take this route because Pillow in Pyodide lists them but has no JPEG 2000 decoder. dng is attempted via ffmpeg's TIFF
  decoder and may fail on some raw files.
* Not decodable in the browser build (friendly message): jxl, hdr (Radiance), wbmp.
* EXIF orientation is applied by `photo.py` (`ImageOps.exif_transpose`); for HEIC libheif applies the `irot`/`imir` boxes.
* Limits unchanged: 30 MB file, 40 megapixels (a 12 MP and a 24 MP HEIC encode fine; 50 MP is refused before decoding).

## Known differences and limits

* With the 5.1.4 fallback the slice payload bytes differ from the Converter's ffmpeg 9.0.2 output; with the default 9.0.2 engine they matched in our tests (see the tests in the report); the original GFX service's ffmpeg 6.1.3 differs from both.
  per-frame header (SPS/PPS/SEI, 9728 bytes) is the frozen one and matched a native run byte for byte.
* The "Class 50 identity check" of the gate needs ffprobe, which does not exist in the browser: it only
  logs ("video is ?"). The header verification that decides the stamp does run.
* HEIC/HEIF (iPhone) is decoded by **pillow-heif 1.3.0 / libheif 1.17.3 / libde265** (the Pyodide 314.0.8 wheels, vendored,
  sha256 equal to the lock file). The original photo.py registers the opener itself at import (`try: import pillow_heif`),
  so no code shim is needed: loading the wheel before photo.py is imported is all it takes. This libheif build decodes HEVC
  only (iPhone HEIC); AV1-based HEIF is not decodable by it.
* **EXR cannot be decoded** with the 9.0.2 core (it has no EXR decoder); an EXR upload is reported with a clear message.
* Memory (wasm32): files up to 30 MB and 40 megapixels; a friendly message is shown on out-of-memory.
  Photo clips with the default zoom peak at 2.4-3.1 GB of browser memory (12 s). A 24 MP JPEG encoded fine in the earlier static-photo build (peak about 1.9 GB). Workers are recreated for every job and
  terminated afterwards, so wasm memory is released.
* The credit typeface is a generic system font; the licensed house face is not included, so the strap is
  1-2% narrower/wider than the Converter's on a typical handle.
* Encoding time (test PC): Photo default 12 s clip about 31-37 s; Credit MXF pair about 15 s (9.0.2 multi-thread); Credit with the 5.1.4 fallback about 45 s.
* Credit link parsing is offline only; a link that does not name the poster asks you to type the username.

## Files

`index.html`, `style.css`, `app.js` (tabs/Photo wiring), `photo-options.js` (Photo options panel), `ui.js` + `credit.js` (Credit tab), `mxf-panel.js`
(output panel), `engine.js` (workers), `pipeline.js` (encode orchestration, same step order as `encode.py`),
`ffmpeg-worker.js`, `py-worker.js`, `py/` (Python), `vendor/ffmpeg/` (ffmpeg-core, same files as the MOPS
Extractor extension), `vendor/pyodide/` (Pyodide 314.0.8 core + Pillow, pillow-heif, cffi, pycparser wheels; sha256 matches the lock file),
`licenses/` and `THIRD_PARTY_NOTICES.txt` (components, licences, source locations; linked from the page footer).
