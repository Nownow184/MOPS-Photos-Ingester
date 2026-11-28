"""Browser glue for the Photo / Credit -> AVC-Intra Class 50 MXF port.

Runs inside Pyodide. NOT part of the frozen byte layer. It only
  * hands bytes in and out of the unchanged original modules
    (app/photo.py, app/encode.py, app/avci_core.py: byte-identical copies),
  * replaces the OS-process plumbing (stdin/stdout pipes, ffmpeg subprocesses)
    with virtual-FS files that the page's wasm ffmpeg reads and writes.
No AVC-Intra byte, SEI/SPS/VUI template, descriptor or verify logic lives here.
"""
import io
import json
import os
import re
import sys
from pathlib import Path

WORK = Path("/work")
WORK.mkdir(parents=True, exist_ok=True)
(WORK / "out").mkdir(exist_ok=True)

# Fixed output format, hard-coded (the original service is AVC-I Class 50 only).
FMT_KEY = "AVC-I"
RESOLUTION = "1440x1080"          # app/main.py _RESOLUTION
DEFAULT_PREFIX = "GFX"            # gfx_core.GFX_DEFAULT_PREFIX
CREDIT_SECS = 8.0                 # gfx_core.SOCIAL_DEFAULT_SECS
CREDIT_FPS = 50                   # gfx_core.GFX_DELIVERY_FPS
CAPTION_W, CAPTION_H = 1920, 1080  # gfx_core.CAPTION_W/H
MAX_PIXELS_WEB = 40_000_000       # wasm32 memory cap (original: 100 MP); credit path only
SHRINK_PIXELS = 32_000_000        # still pictures above this are reduced before the encoder (the output is 1920x1080)
MAX_DECODE_PIXELS = 160_000_000   # Pillow route, any format but JPEG
MAX_DECODE_PIXELS_JPEG = 400_000_000   # JPEG is decoded at reduced scale (Pillow draft), so memory stays small
# Photo: duration / fit mode are the original's defaults (photo.DEFAULT_STILL_SECS = 8,
# photo.DEFAULT_FIT_MODE = "fit") and are read from photo.py itself below.

_LOG = []


def _log(msg):
    _LOG.append(str(msg))


def take_log():
    out = list(_LOG)
    _LOG.clear()
    return out


# -- naming: verbatim from app/main.py (_text/_clean_prefix/_make_stem/_base_name/_naming)
def _text(value):
    return str(value or "").strip()


def _clean_prefix(value):
    return re.sub(r"[^\w\s\-]", "", _text(value)).upper().strip()


def _make_stem(title, kind_word):
    stem = re.sub(r"[^A-Za-z0-9 _-]+", "", _text(title).upper())[:40]
    return stem.strip() or kind_word


def _base_name(prefix, stem, kind_word):
    return " ".join(part for part in (prefix, stem, kind_word) if part)


def naming(prefix, output_title, fallback, kind_word):
    p = _clean_prefix(DEFAULT_PREFIX if prefix is None else prefix)
    title = _text(output_title) or fallback
    stem = _make_stem(title, kind_word)
    return _base_name(p, stem, kind_word)


# -- stage 1a: photo -> raw RGB frame, using the ORIGINAL photo._prepare ------------
_CAPTURE = []


def _install_photo_patches(photo):
    """Swap only photo._spawn / photo._write_streams (the subprocess plumbing)."""
    class _Rec:
        def __init__(self, dest, w, h):
            self.dest, self.w, self.h = Path(dest), w, h

    def _spawn(dest, raster_w, raster_h):
        return _Rec(dest, raster_w, raster_h), None

    def _write_streams(streams, n_frames):
        for payload, rec, _err in streams:
            raw = rec.dest.with_suffix(".rgb")
            raw.write_bytes(payload)           # ONE frame; ffmpeg loops it n_frames times
            rec.dest.write_bytes(b"\0")        # placeholder so photo's own is_file() check passes
            _CAPTURE.append({"dest": rec.dest.name, "raw": raw.name, "rawpath": str(raw),
                             "w": rec.w, "h": rec.h, "n_frames": n_frames})

    photo._spawn = _spawn
    photo._write_streams = _write_streams


def photo_support(filename):
    """Whether the unchanged photo.is_supported() accepts this file name here (Pillow + pillow-heif)."""
    from app import photo
    return json.dumps({"ok": bool(photo.is_supported(filename)),
                       "heif": bool(photo.HEIF_AVAILABLE), "avif": bool(photo.AVIF_AVAILABLE),
                       "exts": sorted(photo.supported_extensions())})


def photo_prepare(filename, prefix, title):
    """Runs photo.prepare_still_pair() unchanged (minus subprocess plumbing)."""
    from app import photo
    from PIL import Image
    photo.MAX_PIXELS = MAX_PIXELS_WEB
    photo.MAX_MEGAPIXELS = MAX_PIXELS_WEB / 1_000_000.0
    Image.MAX_IMAGE_PIXELS = MAX_PIXELS_WEB
    _install_photo_patches(photo)
    _CAPTURE.clear()
    updir = WORK / "up"
    updir.mkdir(exist_ok=True)
    src = updir / Path(filename).name
    src.write_bytes((WORK / "upload.bin").read_bytes())
    tmp = WORK / "stage"
    tmp.mkdir(exist_ok=True)
    fill, matte = photo.prepare_still_pair(
        src=src, tmp_dir=tmp, duration=photo.DEFAULT_STILL_SECS,
        fit_mode=photo.DEFAULT_FIT_MODE, resolution=RESOLUTION, log=_log)
    base = naming(prefix, title, photo._safe_stem(src), "PHOTO")
    parts = []
    for cap in _CAPTURE:
        label = "MATTE" if cap["dest"].endswith("MATTE.mov") else "FILL"
        parts.append({"label": label, "name": f"{base} {label}", "mov": cap["dest"],
                      "raw": cap["raw"], "rawpath": cap["rawpath"], "w": cap["w"], "h": cap["h"],
                      "n_frames": cap["n_frames"], "fps": photo.gfx_core.CAPTION_FPS, "kind": "photo"})
    return json.dumps({"base": base, "parts": parts, "log": take_log()})


# -- stage 1a (Converter picture route): decode the picture to raw pixels, plan the Converter's own graph --------
# The Converter hands ffmpeg the ORIGINAL picture and builds the still clip with its own filter graph (py/web_still.py: verbatim
# Converter source). The browser's ffmpeg has no PNG decoder, so the picture is decoded here (Pillow / pillow-heif, EXIF applied by the
# unchanged photo._load_oriented) and handed to ffmpeg as raw RGB/RGBA, which is bit-identical to ffmpeg's own PNG decode.
def _shrink_if_huge(src):
    """A Pillow-route picture above SHRINK_PIXELS: scale it down (JPEG at reduced decode scale, others decoded then resized with a box
    pre-reduction) and keep its EXIF in a PNG, so photo._load_oriented still applies the orientation. Returns (new_path, info) or None."""
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = None
    with Image.open(src) as im:
        w, h = im.size
        n = w * h
        if n <= SHRINK_PIXELS:
            return None
        fmt = im.format
        limit = MAX_DECODE_PIXELS_JPEG if fmt == "JPEG" else MAX_DECODE_PIXELS
        if n > limit:
            raise ValueError(f"{(fmt or src.suffix.lstrip('.')).upper()} pictures above {limit / 1e6:.0f} MP cannot be decoded in the browser "
                             f"({n / 1e6:.1f} MP here). Convert it to a smaller picture first.")
        k = (SHRINK_PIXELS / n) ** 0.5
        tw, th = max(1, int(w * k)), max(1, int(h * k))
        exif = None
        try:
            ex = im.getexif()
            if len(ex):
                exif = ex.tobytes()
        except Exception:
            exif = None
        if fmt == "JPEG":
            im.draft("RGB", (tw, th))
        im.load()
        if im.mode not in ("RGB", "RGBA"):
            im = im.convert("RGBA" if ("A" in im.getbands() or "transparency" in im.info) else "RGB")
        small = im.resize((tw, th), Image.LANCZOS, reducing_gap=3.0)
    dst = src.with_name(src.stem + "_reduced.png")
    kw = {"compress_level": 1}
    if exif:
        kw["exif"] = exif
    small.save(dst, "PNG", **kw)
    _log(f"[still] {w}x{h} ({n / 1e6:.1f} MP) reduced to {tw}x{th} by Pillow ({fmt})")
    return dst, {"from": [w, h], "to": [tw, th]}


_TIFF_DEFLATE = (8, 32946)          # Deflate / Adobe Deflate (ZIP): the browser build of libtiff has no zlib codec


def _check_tiff(src, err):
    """A TIFF this browser build cannot decode must fail with a clear message, never yield an empty (black) picture."""
    from PIL import Image
    msg = ("This TIFF uses a compression the browser cannot read{}. Save it as an uncompressed or LZW TIFF, "
           "or as PNG or JPEG, and try again.")
    saved, Image.MAX_IMAGE_PIXELS = Image.MAX_IMAGE_PIXELS, None
    try:
        im = Image.open(src)
    finally:
        Image.MAX_IMAGE_PIXELS = saved
    with im:
        comp = im.tag_v2.get(259) if hasattr(im, "tag_v2") else None
        if comp in _TIFF_DEFLATE:
            raise err(msg.format(" (ZIP / Deflate)"))
        if im.width * im.height > MAX_DECODE_PIXELS:   # the size check further on reports this one
            return
        try:
            im.load()
        except OSError:
            raise err(msg.format(""))


def still_decode(filename):
    """Decode WORK/upload.bin -> WORK/still.raw (rgb24, or rgba when the picture really has transparency)."""
    from app import photo
    from PIL import Image
    photo.MAX_PIXELS = MAX_PIXELS_WEB
    photo.MAX_MEGAPIXELS = MAX_PIXELS_WEB / 1_000_000.0
    Image.MAX_IMAGE_PIXELS = MAX_PIXELS_WEB
    updir = WORK / "up"
    updir.mkdir(exist_ok=True)
    src = updir / Path(filename).name
    src.write_bytes((WORK / "upload.bin").read_bytes())
    if src.suffix.lower() in (".tif", ".tiff"):
        _check_tiff(src, photo.PhotoError)
    reduced = None
    try:
        r = _shrink_if_huge(src)
    finally:
        pass
    if r:
        src, reduced = r
    photo.MAX_PIXELS = SHRINK_PIXELS * 2
    photo.MAX_MEGAPIXELS = photo.MAX_PIXELS / 1_000_000.0
    Image.MAX_IMAGE_PIXELS = None
    img = photo._load_oriented(src, _log)            # frame 0, EXIF orientation applied, RGBA
    has_alpha = photo._alpha_band(img) is not None   # real (non-opaque) transparency
    if has_alpha:
        raw, pix = img.tobytes(), "rgba"
    else:
        raw, pix = img.convert("RGB").tobytes(), "rgb24"
    (WORK / "still.raw").write_bytes(raw)
    cw, ch = img.width, img.height                    # coded size (what ffprobe reports); HEIC irot is already applied by libheif
    if src.suffix.lower() not in (".heic", ".heif", ".hif"):
        try:
            with Image.open(src) as _im:
                cw, ch = _im.size
        except Exception:
            pass
    return json.dumps({"reduced": reduced, "w": img.width, "h": img.height, "cw": cw, "ch": ch, "pix": pix, "has_alpha": has_alpha,
                       "stem": photo._safe_stem(src), "log": take_log()})


def still_bar_request(spec_json):
    import web_still
    return web_still.bar_scan_request(spec_json)


def still_bar_result(spec_json):
    import web_still
    raw = (WORK / "bars.raw").read_bytes()
    box = json.loads(web_still.bar_scan_result(spec_json, raw))
    return json.dumps({"box": box, "log": web_still.bar_scan_log()})


def _converter_sanitize(name):
    """converter/naming.py sanitize_filename: accents folded, symbols to spaces, single spaces, upper case."""
    import unicodedata
    s = unicodedata.normalize("NFC", str(name or ""))
    s = "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))
    s = re.sub(r"[^A-Za-z0-9% ]", " ", s)
    return re.sub(r"\s+", " ", s).strip().upper()


def _converter_still_name(prefix, title, stem, tokens, is_mp4):
    """converter/naming.py build_output_filename for a still: '[PREFIX ]NAME  TOKENS'. A set title replaces the file name; MXF gets
    the prefix unless the name already holds it as a word, MP4 never does (as the Converter). No FILL: a still has no MATTE."""
    base = _converter_sanitize(_text(title)) or _converter_sanitize(stem) or "PICTURE"
    pfx = _converter_sanitize(prefix)
    name = base
    if not is_mp4 and pfx and not re.search(r"\b" + re.escape(pfx) + r"\b", base):
        name = f"{pfx} {base}"
    if tokens:
        name += "  " + " ".join(tokens)
    return name


def still_plan(spec_json, prefix, title, stem):
    """spec -> the Converter's graph for this picture and options (web_still.plan), wrapped as an encode part."""
    import web_still
    spec = json.loads(spec_json)
    plan = json.loads(web_still.plan(spec_json))
    base = _converter_still_name(prefix, title, stem, plan.get("name_tokens") or [], spec.get("target") == "mp4")
    part = {"label": "Photo", "name": base, "mov": "still.rgb", "raw": "still.rgb", "rawpath": "/work/still.raw",
            "w": spec["width"], "h": spec["height"], "n_frames": plan["frames"], "fps": 25, "kind": "still", "plan": plan}
    return json.dumps({"base": base, "parts": [part], "plan": plan, "log": take_log()})


# -- stage 1b: credit frame -> raw FILL/MATTE frames --------------------------------
# The four pixel lines below are transcribed from gfx_core._sc_render_fill_matte.
def credit_prepare(handle, prefix, title):
    from PIL import Image
    rgba = (WORK / "credit_rgba.bin").read_bytes()
    frm = Image.frombytes("RGBA", (CAPTION_W, CAPTION_H), rgba)
    black = Image.new("RGBA", (CAPTION_W, CAPTION_H), (0, 0, 0, 255))
    fill_bytes = Image.alpha_composite(black, frm).convert("RGB").tobytes()
    _a = frm.split()[3]
    matte_bytes = Image.merge("RGB", (_a, _a, _a)).tobytes()
    (WORK / "credit_fill.rgb").write_bytes(fill_bytes)
    (WORK / "credit_matte.rgb").write_bytes(matte_bytes)
    n = max(1, int(round(float(CREDIT_SECS) * 25))) * (CREDIT_FPS // 25)   # n_frames * GFX_DELIVERY_STEP
    base = naming(prefix, title, _text(handle), "CREDIT")
    parts = [
        {"label": "FILL", "name": f"{base} FILL", "mov": "credit_fill.mov", "raw": "credit_fill.rgb", "rawpath": "/work/credit_fill.rgb",
         "w": CAPTION_W, "h": CAPTION_H, "n_frames": n, "fps": CREDIT_FPS, "kind": "credit"},
        {"label": "MATTE", "name": f"{base} MATTE", "mov": "credit_matte.mov", "raw": "credit_matte.rgb", "rawpath": "/work/credit_matte.rgb",
         "w": CAPTION_W, "h": CAPTION_H, "n_frames": n, "fps": CREDIT_FPS, "kind": "credit"},
    ]
    return json.dumps({"base": base, "parts": parts, "log": take_log()})


def qtrle_args(part_json):
    """The photo._spawn / gfx_core._sc_render_fill_matte._spawn argument list with
    only the input changed: stdin pipe -> looped single-frame file."""
    part = json.loads(part_json)
    return json.dumps(["-hide_banner", "-loglevel", "error",
                       "-f", "rawvideo", "-pix_fmt", "rgb24",
                       "-s", f"{part['w']}x{part['h']}", "-r", str(part["fps"]),
                       "-stream_loop", str(part["n_frames"] - 1), "-i", part["raw"],
                       "-c:v", "qtrle", "-pix_fmt", "rgb24", part["mov"]])


# -- the Converter's filter graphs -----------------------------------------------------------------------------------
# encode.py (an older lift) pins every scale tv:tv and ends with a tv->pc range expansion. The CURRENT MOPS Converter (v1.3.20.31)
# does not: it pins the BT.709 matrix on every scale, keeps the range it was given and tags the colourspace. Measured against the
# Converter's own output, the old chain puts black at a different luma value (about 29 dB PSNR on the encoder input) while the
# graphs below reach 100 % identical NAL units for credit frames. encode.py still builds every other part of the command lines;
# only the filter_complex string is replaced here, through _build_avci_split's own vfilter argument.
#   credit: converter/gfx_social.py clips take the Converter's inline route (GFX pixels are drawn legal range, range preserved):
CONVERTER_CREDIT_VFILTER = (
    "[0:v]scale=iw*sar:ih:in_range=tv:out_range=tv:out_color_matrix=bt709,"
    "scale=1920:1080:interl=-1:force_original_aspect_ratio=decrease:in_range=tv:out_range=tv:in_color_matrix=bt709:out_color_matrix=bt709,"
    "pad=1920:1080:(ow-iw)*0.5:(oh-ih)*0.5,"
    "scale=1440:1080:in_range=tv:out_range=tv:in_color_matrix=bt709:out_color_matrix=bt709,"
    "setdar=16/9,fps=50,interlace=scan=tff:lowpass=0,setparams=colorspace=bt709[out]")
#   photo: the colour/range tail of the Converter's picture route (full range in and out, BT.709), applied to the 1920x1080 RGB frame
#   Pillow composed (the Converter feeds ffmpeg the original picture instead; the browser's ffmpeg has no PNG decoder, no zscale and no
#   SIMD, so the picture itself cannot be bit-identical, see README):
CONVERTER_PHOTO_VFILTER = (
    "[0:v]scale=iw:ih:in_range=pc:out_range=pc:out_color_matrix=bt709,format=yuv420p,"
    "scale=1920:1080:flags=lanczos:in_range=pc:out_range=pc:in_color_matrix=bt709:out_color_matrix=bt709,"
    "scale=1440:1080:in_range=pc:out_range=pc:in_color_matrix=bt709:out_color_matrix=bt709,"
    "setdar=16/9,fps=50,interlace=scan=tff:lowpass=0,setparams=colorspace=bt709[out]")


# -- stage 2: build the ORIGINAL encode.py command lines, retarget pipes to files ---
def build_commands(part_json):
    from app import encode, avci_core
    part = json.loads(part_json)
    spec = encode.FORMATS[FMT_KEY]
    raster = encode._resolve_raster(spec, RESOLUTION, FMT_KEY, _log)
    vfilter = encode._build_vfilter(spec, raster)        # encode.py's own (kept for the log); replaced below
    vfilter = CONVERTER_CREDIT_VFILTER if part.get("kind") == "credit" else CONVERTER_PHOTO_VFILTER
    # probe_duration() is ffprobe format=duration of the qtrle mov == frames / fps
    duration_sec = part["n_frames"] / float(part["fps"])
    if part.get("kind") == "still":                     # the Converter's own picture graph and clip length
        vfilter = part["plan"]["vfilter_browser"]
        duration_sec = float(part["plan"]["seconds"])
    clean = Path("/work/out") / f"{part['name']}{spec['ext']}"
    stamped = Path(avci_core._avci_stamped_name(str(clean)))
    vcmd, mcmd = encode._build_avci_split(Path(part["mov"]), stamped, vfilter, duration_sec)
    if part.get("kind") == "still":                     # the Converter's input options go in front of -i
        i_in = vcmd.index("-i")
        vcmd[i_in:i_in] = [str(a) for a in part["plan"]["input_args_browser"]]
    mcmd = encode._with_interleave_delta(mcmd)
    rewrap, nut_mux = encode._nut_rewrap_split(mcmd)
    assert rewrap is not None and nut_mux is not None, "expected NUT rewrap topology"
    mcmd = nut_mux

    def retarget(cmd, mapping):
        out = []
        for a in cmd[1:]:                       # drop the executable name
            a = str(a)
            if a == str(stamped):
                a = "out.mxf"
            out.append(mapping.get(a, a))
        return out
    v = retarget(vcmd, {"pipe:1": "enc.h264"})
    r = retarget(rewrap, {"pipe:0": "patched.h264", "pipe:1": "mid.nut"})
    m = retarget(mcmd, {"pipe:0": "mid.nut"})
    return json.dumps({"vcmd": v, "rewrap": r, "mux": m, "stamped": str(stamped), "clean": str(clean),
                       "duration": duration_sec, "vfilter": vfilter, "log": take_log(),
                       "orig": {"enc": [str(x) for x in vcmd], "rewrap": [str(x) for x in rewrap],
                                "mux": [str(x) for x in mcmd]}})


def patch_stream(uid_seed_hex):
    """encode._run_avci_split's pump, with files for pipes: unchanged avci_core calls."""
    from app import avci_core
    seed = bytes.fromhex(uid_seed_hex)
    header = avci_core._avci_build_patch_header(seed)
    src = io.BytesIO((WORK / "enc.h264").read_bytes())
    out = io.BytesIO()
    avci_core._avci_stream_patch(src.read, out.write, header=header)
    data = out.getvalue()
    (WORK / "patched.h264").write_bytes(data)
    return len(data)


def gate(stamped, clean):
    """encode._avci_gate unchanged. The MXF must already sit at `stamped`."""
    from app import encode
    ok, msg, final = encode._avci_gate(Path(stamped), Path(clean), _log)
    return json.dumps({"ok": bool(ok), "msg": str(msg), "name": Path(final).name,
                       "stamped": (not ok), "log": take_log()})
