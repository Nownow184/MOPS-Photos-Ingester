"""Photo / stills ingest for MOPS GFX Web.

An uploaded still is turned into the same kind of lossless qtrle .mov
intermediate that the graphics renderers produce, so ``app/encode.py``
can take it down one identical broadcast path. One encode path, two
producers: the photo path never grows its own encoder arguments, its
own colour handling, or its own AVC-Intra patching, because it hands
``encode.py`` a file that is indistinguishable in kind from a caption
FILL.

Differences from the desktop MOPS Converter application's picture path
------------------------------------------------------------------------
The desktop application builds one giant ``-filter_complex`` that loops
the still, scales it, optionally lays it over a blurred copy of itself
(the "curtain"), and applies a Ken-Burns zoom, all inside the single
ffmpeg process that also writes the MXF. That fuses composition and
delivery. Here the composition is done in Pillow and delivery is a
separate step, so:

  * ``fit`` / ``fill`` are done with Pillow resize + pad / centre-crop,
    matching the geometry of ffmpeg's
    ``force_original_aspect_ratio=decrease`` + ``pad`` and
    ``=increase`` + ``crop`` respectively.
  * The curtain (blurred background), Ken-Burns zoom, alpha-bbox crop,
    and black-bar auto-crop are not reproduced. They are
    picture-styling options of the desktop application, not part of
    the minimal upload-to-clip flow this module provides.
  * ``loop=...,trim=duration=...`` becomes "write the same frame bytes
    n times".
  * The interlace/lowpass suffix, ``format=yuv420p`` anchoring,
    8-track silent audio, ``-timecode``, and the AVC-Intra byte patch
    all belong to the broadcast encode and are ``encode.py``'s job,
    exactly as they are for a caption FILL.

Duration matches the desktop MOPS Converter application: a still's
length is a configurable value, not derived from the file, with a
floor of one second.
"""
from __future__ import annotations

import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from typing import Callable, Optional

from PIL import Image, ImageOps

from app import gfx_core


__all__ = [
    "IMAGE_EXTS",
    "PhotoError",
    "DEFAULT_STILL_SECS",
    "MAX_MEGAPIXELS",
    "HEIF_AVAILABLE",
    "is_supported",
    "supported_extensions",
    "probe_image",
    "prepare_still",
    "prepare_still_pair",
]


# ---------------------------------------------------------------------------
# Accepted extensions
# ---------------------------------------------------------------------------
# This mirrors the desktop MOPS Converter application's list of
# extensions that make a file a still. It is deliberately wider than
# what this service can actually decode; is_supported() narrows it to
# what Pillow will really open on this box (see below).
IMAGE_EXTS: frozenset[str] = frozenset({
    # Common raster
    ".jpg", ".jpeg", ".jfif",
    ".png", ".bmp", ".tif", ".tiff", ".webp",
    # RAW / professional
    ".dpx", ".exr", ".dng", ".tga", ".avif",
    # Apple / mobile
    ".heic", ".heif",
    # Modern
    ".jxl",
    # Other formats ffprobe recognises
    ".ico", ".psd",
    ".fits",
    ".hdr",
    ".sgi",
    ".pcx",
    ".qoi",
    # broader ffmpeg-decodable image coverage
    ".jp2", ".j2k", ".jpc",
    ".ppm", ".pgm", ".pbm", ".pnm", ".pam",
    ".xpm", ".xwd", ".ras", ".wbmp",
})


# ---------------------------------------------------------------------------
# Limits
# ---------------------------------------------------------------------------
MAX_MEGAPIXELS: float = 100.0
MAX_PIXELS: int = int(MAX_MEGAPIXELS * 1_000_000)

# Pillow's own bomb guard. Set to this module's limit so a hostile file
# trips Pillow's hard error at 2x the limit even on a code path that
# skips the check below.
Image.MAX_IMAGE_PIXELS = MAX_PIXELS

# Default and minimum still duration match the desktop MOPS Converter
# application; the maximum is a sanity cap - nothing sane asks for a
# longer single still.
DEFAULT_STILL_SECS: int = 8
MIN_STILL_SECS: float = 1.0
MAX_STILL_SECS: float = 3600.0

# A qtrle rgb24 intermediate is roughly W*H*3 bytes per frame, with
# very little gain on photographic content. At 4K that is 25 MB a
# frame, so a long 4K still is a multi-gigabyte scratch file. Above
# this the service logs a warning rather than refusing outright; the
# caller may genuinely want it, and the available disk space will say
# if not.
WARN_INTERMEDIATE_BYTES: int = 4 * 1024 * 1024 * 1024

# SOURCE resolution passes the still's own raster through. The desktop
# MOPS Converter application can afford that because it encodes in one
# pass; this service would first write a lossless intermediate at that
# size, so a 60 MP camera still would produce a scratch file measured
# in hundreds of gigabytes. Cap the SOURCE raster at UHD instead.
MAX_SOURCE_RASTER_W: int = 3840
MAX_SOURCE_RASTER_H: int = 2160


class PhotoError(RuntimeError):
    """Raised when a still cannot be accepted or prepared.

    The message is written for the end user, not just a developer.
    """


# ---------------------------------------------------------------------------
# Optional decoders
# ---------------------------------------------------------------------------
# HEIC/HEIF support for images from a phone, and AVIF. Registered at
# import so the Pillow extension registry - which is what
# is_supported() consults - reflects reality. If the wheel is missing,
# .heic simply stops being a supported extension; it is never accepted
# and then failed on later in the pipeline.
HEIF_AVAILABLE: bool = False
AVIF_AVAILABLE: bool = False
try:
    import pillow_heif  # type: ignore[import-not-found]

    pillow_heif.register_heif_opener()
    HEIF_AVAILABLE = True
    try:
        pillow_heif.register_avif_opener()
        AVIF_AVAILABLE = True
    except Exception:  # noqa: BLE001 - older pillow-heif has no AVIF opener
        pass
except Exception:  # noqa: BLE001 - wheel absent or broken; degrade, never crash
    pass

if not AVIF_AVAILABLE:
    # Pillow 11.3+ can carry its own AVIF plugin. Ask the registry, not the
    # version number.
    try:
        AVIF_AVAILABLE = (
            ".avif" in {e.lower() for e in Image.registered_extensions()}
        )
    except Exception:  # noqa: BLE001
        pass


_EXIF_ORIENTATION_TAG = 0x0112


# ---------------------------------------------------------------------------
# Support probing
# ---------------------------------------------------------------------------

def _pillow_extensions() -> frozenset[str]:
    """Returns the extensions Pillow can open in this process right now.

    Returns:
        The lower-cased extensions from Pillow's own plugin registry.
    """
    try:
        Image.init()          # force all plugins to register
        return frozenset(e.lower() for e in Image.registered_extensions())
    except Exception:  # noqa: BLE001
        return frozenset()


def supported_extensions() -> frozenset[str]:
    """Returns the still extensions this box can really decode.

    This is the intersection of the desktop MOPS Converter
    application's still extensions (IMAGE_EXTS) and what Pillow can
    actually open in this process.

    Returns:
        The subset of IMAGE_EXTS that Pillow can open here.
    """
    return frozenset(IMAGE_EXTS & _pillow_extensions())


def is_supported(filename: str) -> bool:
    """Reports whether a filename names a still this service can convert.

    Membership of :data:`IMAGE_EXTS` alone is not enough: that list
    includes formats Pillow has no decoder for (.dpx, .exr, .jxl) and
    formats that depend on an optional wheel (.heic/.heif via
    pillow-heif). Rejecting those here is the point: the alternative is
    accepting the upload and failing three steps later with a cryptic
    ffmpeg error.

    Args:
        filename: The uploaded filename, with or without a path.

    Returns:
        True when the extension is both in IMAGE_EXTS and currently
        openable by Pillow.
    """
    ext = Path(str(filename or "")).suffix.lower()
    if not ext or ext not in IMAGE_EXTS:
        return False
    return ext in _pillow_extensions()


# ---------------------------------------------------------------------------
# Probing
# ---------------------------------------------------------------------------

def _orientation_of(img: Image.Image) -> int:
    """Returns the EXIF orientation tag value, or 1 when absent or invalid."""
    try:
        raw = img.getexif().get(_EXIF_ORIENTATION_TAG, 1)
        val = int(raw)
    except Exception:  # noqa: BLE001 - corrupt or absent EXIF is not an error
        return 1
    return val if 1 <= val <= 8 else 1


def _structural_alpha(img: Image.Image) -> bool:
    """Returns True when the image mode or metadata carries an alpha channel."""
    if img.mode in ("RGBA", "LA", "PA", "La"):
        return True
    return "transparency" in img.info


def _alpha_band(img: Image.Image) -> Optional[Image.Image]:
    """Returns the image's alpha as an 'L' band.

    Args:
        img: The source image.

    Returns:
        The alpha band, or None when the image is fully opaque.
    """
    if not _structural_alpha(img):
        return None
    rgba = img if img.mode == "RGBA" else img.convert("RGBA")
    band = rgba.getchannel("A")
    lo, _hi = band.getextrema()
    return None if lo >= 255 else band


def probe_image(src: Path) -> dict:
    """Describes a still without preparing it.

    Determining ``has_transparency`` decodes the image, so this is not
    a header-only peek. It is called once per upload, which is a file
    that is about to be rendered anyway.

    Args:
        src: Path to the image file.

    Returns:
        A dict with ``width``/``height`` as stored, ``oriented_width``/
        ``oriented_height`` as they will be after EXIF rotation,
        ``mode``, ``format``, ``orientation`` (EXIF tag 274, 1 when
        absent), ``has_alpha`` (an alpha channel exists),
        ``has_transparency`` (that channel actually contains a
        non-opaque pixel), ``n_frames`` (an animated WebP or GIF
        reports its real count here even though only frame 0 is ever
        used), and ``megapixels``.

    Raises:
        PhotoError: The file cannot be opened, or it busts the
            megapixel limit.
    """
    src = Path(src)
    if not src.is_file():
        raise PhotoError(f"{src.name}: file not found.")

    try:
        with Image.open(src) as img:
            w, h = int(img.width), int(img.height)
            _guard_pixels(src, w, h)
            fmt = (img.format or "").upper()
            mode = img.mode
            orientation = _orientation_of(img)
            n_frames = int(getattr(img, "n_frames", 1) or 1)
            has_alpha = _structural_alpha(img)
            has_transparency = has_alpha and _alpha_band(img) is not None
    except PhotoError:
        raise
    except Image.DecompressionBombError as exc:
        raise PhotoError(
            f"{src.name}: refused as a decompression bomb ({exc})."
        ) from exc
    except Exception as exc:  # noqa: BLE001 - one message for any failure
        raise PhotoError(
            f"{src.name}: could not be read as an image ({exc})."
        ) from exc

    swapped = orientation in (5, 6, 7, 8)
    return {
        "width": w,
        "height": h,
        "oriented_width": h if swapped else w,
        "oriented_height": w if swapped else h,
        "mode": mode,
        "has_alpha": has_alpha,
        "has_transparency": has_transparency,
        "orientation": orientation,
        "format": fmt,
        "n_frames": n_frames,
        "megapixels": round((w * h) / 1_000_000.0, 2),
    }


def _guard_pixels(src: Path, w: int, h: int) -> None:
    """Raises PhotoError when the dimensions are invalid or too large.

    Args:
        src: The source file, used only for the error message.
        w: Width in pixels.
        h: Height in pixels.

    Raises:
        PhotoError: `w` or `h` is non-positive, or `w * h` exceeds
            MAX_PIXELS.
    """
    if w <= 0 or h <= 0:
        raise PhotoError(
            f"{src.name}: reports a zero dimension ({w}x{h}); the file "
            f"is unusable."
        )
    if w * h > MAX_PIXELS:
        raise PhotoError(
            f"{src.name} is {w}x{h} ({(w * h) / 1_000_000.0:.1f} megapixels). "
            f"The limit is {MAX_MEGAPIXELS:.0f} MP - resize it before "
            f"uploading."
        )


# ---------------------------------------------------------------------------
# Resolution / geometry
# ---------------------------------------------------------------------------
# The intermediate is rendered in the working space, not the delivery
# raster. 1440x1080 AVC-I is a 16:9 picture squeezed anamorphically at
# encode time, so composing at 1440 would throw away horizontal detail
# before the squeeze; the desktop MOPS Converter application composes
# 1440 output in a 1920x1080 working space for exactly this reason.
# encode.py applies the final scale.
_WORKING_SPACES: dict[str, Optional[tuple[int, int]]] = {
    "1440X1080": (1920, 1080),
    "1920X1080": (1920, 1080),
    "3840X2160": (3840, 2160),
    "SOURCE": None,
}

FIT_MODES: frozenset[str] = frozenset({"fit", "fill"})
DEFAULT_FIT_MODE: str = "fit"
DEFAULT_RESOLUTION: str = "1440x1080"


def _normalise_resolution(resolution: str) -> str:
    """Normalises a resolution string to one of the _WORKING_SPACES keys.

    The dropdown offers four options, so this matches on the numbers
    that identify them rather than on an exact string - "1440",
    "1440x1080", and the label "3840x2160 (4K)" all have to land
    somewhere sensible.

    Args:
        resolution: A UI label, short code, or loosely typed value.

    Returns:
        One of "1440X1080", "1920X1080", "3840X2160", or "SOURCE".

    Raises:
        PhotoError: `resolution` does not match any known value.
    """
    raw = str(resolution or "").strip().upper()
    if not raw:
        return "1440X1080"
    if "SOURCE" in raw or "NATIVE" in raw:
        return "SOURCE"
    if "3840" in raw or "2160" in raw or "4K" in raw or "UHD" in raw:
        return "3840X2160"
    if "1440" in raw:
        return "1440X1080"
    if "1920" in raw or "1080" in raw or raw in ("HD", "FHD"):
        return "1920X1080"
    raise PhotoError(
        f"Unknown resolution {resolution!r}. "
        "Expected 1440x1080, 1920x1080, 3840x2160 (4K) or Source."
    )


def _normalise_fit_mode(fit_mode: str) -> str:
    """Normalises a fit-mode string to "fit" or "fill".

    Args:
        fit_mode: A loosely typed fit-mode value.

    Returns:
        "fit" or "fill".

    Raises:
        PhotoError: `fit_mode` does not match any known value.
    """
    val = str(fit_mode or DEFAULT_FIT_MODE).strip().lower()
    if val in ("", "fit", "letterbox", "pillarbox", "contain", "decrease"):
        return "fit"
    if val in ("fill", "cover", "crop", "increase"):
        return "fill"
    raise PhotoError(
        f"Unknown fit mode {fit_mode!r}. Expected 'fit' or 'fill'."
    )


def _legalise(w: int, h: int) -> tuple[int, int]:
    """Rounds down to an even width and a height that is a multiple of 4.

    Matches the desktop MOPS Converter application's own legalisation
    rule for a Source-resolution raster.

    Args:
        w: Width in pixels.
        h: Height in pixels.

    Returns:
        The legalised (width, height).
    """
    return max(2, w - (w % 2)), max(4, h - (h % 4))


def _resolve_raster(
    resolution: str, img_w: int, img_h: int, log: Callable[[str], None],
) -> tuple[int, int]:
    """Resolves the working-space raster for a resolution and image size.

    Args:
        resolution: A UI label, short code, or loosely typed value.
        img_w: The source image width in pixels.
        img_h: The source image height in pixels.
        log: Callback invoked when the Source raster is capped.

    Returns:
        The (width, height) to compose at.

    Raises:
        PhotoError: `resolution` does not match any known value.
    """
    key = _normalise_resolution(resolution)
    space = _WORKING_SPACES[key]
    if space is not None:
        return space

    w, h = img_w, img_h
    if w > MAX_SOURCE_RASTER_W or h > MAX_SOURCE_RASTER_H:
        scale = min(MAX_SOURCE_RASTER_W / w, MAX_SOURCE_RASTER_H / h)
        w, h = max(2, int(round(w * scale))), max(2, int(round(h * scale)))
        log(f"[Photo] Source resolution {img_w}x{img_h} capped to {w}x{h}: "
            "a lossless intermediate at the native raster would be "
            "enormous.")
    return _legalise(w, h)


def _placed_size(img_w: int, img_h: int, raster_w: int, raster_h: int,
                 fit_mode: str) -> tuple[int, int]:
    """Scaled size before pad (fit) or crop (fill), matching ffmpeg's
    force_original_aspect_ratio=decrease / =increase."""
    if fit_mode == "fill":
        scale = max(raster_w / img_w, raster_h / img_h)
    else:
        scale = min(raster_w / img_w, raster_h / img_h)
    sw = max(1, int(round(img_w * scale)))
    sh = max(1, int(round(img_h * scale)))
    if fit_mode == "fill":
        # Rounding can leave a side a pixel short of the raster, which would
        # make the centre crop invalid. A <=1 px bump is invisible.
        sw, sh = max(sw, raster_w), max(sh, raster_h)
    return sw, sh


# ---------------------------------------------------------------------------
# Frame composition
# ---------------------------------------------------------------------------

def _load_oriented(src: Path, log: Callable[[str], None]) -> Image.Image:
    """Opens frame 0 of a still, applies EXIF orientation, returns RGBA.

    Args:
        src: Path to the image file.
        log: Callback invoked for a multi-frame or reoriented image.

    Returns:
        The oriented image, converted to RGBA.

    Raises:
        PhotoError: The file cannot be opened, or it busts the
            megapixel limit.
    """
    try:
        img = Image.open(src)
    except Image.DecompressionBombError as exc:
        raise PhotoError(
            f"{src.name}: refused as a decompression bomb ({exc})."
        ) from exc
    except Exception as exc:  # noqa: BLE001
        raise PhotoError(
            f"{src.name}: could not be read as an image ({exc})."
        ) from exc

    with img:
        _guard_pixels(src, int(img.width), int(img.height))

        n_frames = int(getattr(img, "n_frames", 1) or 1)
        if n_frames > 1:
            # Animated WebP/GIF/APNG: the still path takes frame 0, the
            # same as the desktop application's picture branch.
            # Animation is a video job.
            try:
                img.seek(0)
            except Exception:  # noqa: BLE001
                pass
            log(
                f"[Photo] {src.name} holds {n_frames} frames; using "
                f"frame 1 as the still."
            )

        orientation = _orientation_of(img)
        try:
            oriented = ImageOps.exif_transpose(img) or img
        except Exception:  # noqa: BLE001 - malformed EXIF must not lose it
            oriented = img
        if orientation != 1:
            log(f"[Photo] EXIF orientation {orientation} applied "
                f"({img.width}x{img.height} -> "
                f"{oriented.width}x{oriented.height}).")

        rgba = oriented.convert("RGBA")

    return rgba


def _compose(
    img: Image.Image, raster_w: int, raster_h: int, fit_mode: str,
    pad_alpha: int,
) -> Image.Image:
    """Places a still on the raster: pad for fit, centre-crop for fill.

    ``pad_alpha`` decides what the letterbox/pillarbox bars mean, and
    it is not cosmetic - it is what the bars key as on air. An ordinary
    photo is a full-frame picture, so its bars are opaque black (255)
    and the clip needs no matte at all. A graphic that really keys
    wants its surround punched out, so its bars are transparent (0) and
    travel through to the matte. Padding everything onto a transparent
    canvas would silently turn every letterboxed casual photo into a
    keyed graphic with holes where the bars are.

    Args:
        img: The oriented RGBA source image.
        raster_w: Target raster width in pixels.
        raster_h: Target raster height in pixels.
        fit_mode: "fit" or "fill".
        pad_alpha: Alpha value for the pad bars in "fit" mode (0 or
            255).

    Returns:
        The composed RGBA image at (raster_w, raster_h).
    """
    sw, sh = _placed_size(img.width, img.height, raster_w, raster_h, fit_mode)
    scaled = img.resize((sw, sh), Image.LANCZOS)

    if fit_mode == "fill":
        left = (sw - raster_w) // 2
        top = (sh - raster_h) // 2
        return scaled.crop((left, top, left + raster_w, top + raster_h))

    canvas = Image.new("RGBA", (raster_w, raster_h), (0, 0, 0, pad_alpha))
    # paste() replaces the destination alpha rather than blending, which is what
    # a keyed graphic needs: the picture's own alpha survives onto the canvas.
    canvas.paste(scaled, ((raster_w - sw) // 2, (raster_h - sh) // 2))
    return canvas


def _frame_bytes(frame: Image.Image) -> tuple[bytes, Optional[bytes]]:
    """Builds the FILL/MATTE byte pair for one composed frame.

    Fill is the picture composited over black; matte is the alpha
    replicated to all three channels. A fully opaque still has no key
    to send, so it gets no matte rather than a pointless all-white one.

    Args:
        frame: The composed RGBA frame.

    Returns:
        A (fill_rgb24_bytes, matte_rgb24_bytes_or_none) tuple.
    """
    black = Image.new("RGBA", frame.size, (0, 0, 0, 255))
    fill = Image.alpha_composite(black, frame).convert("RGB").tobytes()

    band = frame.getchannel("A")
    lo, _hi = band.getextrema()
    if lo >= 255:
        return fill, None
    return fill, Image.merge("RGB", (band, band, band)).tobytes()


# ---------------------------------------------------------------------------
# Encoding the intermediate
# ---------------------------------------------------------------------------

def _safe_stem(src: Path) -> str:
    """Returns a filesystem-safe stem derived from `src`'s own stem."""
    stem = re.sub(r"[\\/\x00-\x1f]", " ", Path(src).stem)
    stem = re.sub(r"\s+", " ", stem).strip(" .")
    return stem or "still"


def _spawn(dest: Path, raster_w: int, raster_h: int):
    """Starts ffmpeg reading rawvideo rgb24 on stdin, writing lossless qtrle.

    Matches the command shape gfx_core._locator_render_fill_matte
    uses, so encode.py sees one kind of input regardless of producer.

    Args:
        dest: Output .mov path.
        raster_w: Frame width in pixels.
        raster_h: Frame height in pixels.

    Returns:
        A (subprocess.Popen, stderr_tempfile) tuple.
    """
    err = tempfile.NamedTemporaryFile(
        prefix="photo_", suffix=".log", delete=False,
        dir=gfx_core._mops_tmp_dir(),
    )
    cmd = [
        str(gfx_core.FFMPEG_EXE), "-y", "-hide_banner", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{raster_w}x{raster_h}", "-r", str(gfx_core.CAPTION_FPS),
        "-i", "-",
        "-c:v", "qtrle", "-pix_fmt", "rgb24",
        str(dest),
    ]
    cf = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    proc = subprocess.Popen(
        cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
        stderr=err, creationflags=cf,
    )
    return proc, err


def _drain(err) -> str:
    """Reads, closes, and deletes a subprocess stderr tempfile.

    Args:
        err: The tempfile handle returned by _spawn.

    Returns:
        The captured stderr text, or "" if it could not be read.
    """
    try:
        with open(err.name, "r", encoding="utf-8", errors="replace") as fh:
            detail = fh.read().strip()
    except Exception:  # noqa: BLE001
        detail = ""
    try:
        err.close()
    except Exception:  # noqa: BLE001
        pass
    try:
        os.unlink(err.name)
    except Exception:  # noqa: BLE001
        pass
    return detail


def _write_streams(
    streams: list[tuple[bytes, object, object]], n_frames: int,
) -> None:
    """Writes each stream's single frame n_frames times, then closes out.

    The still is one identical frame repeated, so the pixels are
    rendered once and the same buffer is handed to write() every time:
    no per-frame render, no per-frame allocation.

    Args:
        streams: A list of (frame_bytes, Popen, stderr_tempfile)
            tuples, one per encoder process.
        n_frames: How many times to write each frame.

    Raises:
        PhotoError: A pipe broke or an encoder exited non-zero.
    """
    broke = False
    try:
        for _ in range(n_frames):
            for payload, proc, _err in streams:
                try:
                    proc.stdin.write(payload)
                except (BrokenPipeError, OSError):
                    broke = True
                    break
            if broke:
                break
    finally:
        codes = []
        for _payload, proc, _err in streams:
            try:
                proc.stdin.close()
            except Exception:  # noqa: BLE001
                pass
            try:
                codes.append(proc.wait(timeout=300))
            except Exception:  # noqa: BLE001
                try:
                    proc.kill()
                except Exception:  # noqa: BLE001
                    pass
                codes.append(-1)

    detail = " ".join(
        d for d in (_drain(err) for _payload, _proc, err in streams) if d
    )

    if broke or any(c != 0 for c in codes):
        raise PhotoError(
            f"The still encoder failed (exit {codes}). {detail}".strip()
        )


def _n_frames(duration: float) -> int:
    """Converts a duration in seconds to a frame count at CAPTION_FPS.

    Args:
        duration: Requested duration in seconds.

    Returns:
        The frame count, floored at one second's worth of frames.

    Raises:
        PhotoError: `duration` is not a finite number, or exceeds
            MAX_STILL_SECS.
    """
    dur = float(duration)
    if dur != dur or dur in (float("inf"), float("-inf")):  # NaN / inf
        raise PhotoError(
            f"Duration {duration!r} is not a usable number of seconds."
        )
    if dur > MAX_STILL_SECS:
        raise PhotoError(
            f"Duration {dur:g}s exceeds the {MAX_STILL_SECS:g}s limit "
            f"for a still."
        )
    dur = max(MIN_STILL_SECS, dur)  # Matches the one-second floor above.
    return max(gfx_core.CAPTION_FPS, int(round(dur * gfx_core.CAPTION_FPS)))


def _noop_log(_msg: str) -> None:
    pass


def _prepare(
    src: Path,
    tmp_dir: Path,
    duration: float,
    fit_mode: str,
    resolution: str,
    log: Optional[Callable[[str], None]],
    want_matte: bool,
) -> tuple[Path, Optional[Path]]:
    """Shared body of prepare_still() and prepare_still_pair().

    Args:
        src: Path to the uploaded still.
        tmp_dir: Directory the lossless intermediate is written to.
        duration: Requested duration in seconds.
        fit_mode: "fit" or "fill", or a value _normalise_fit_mode
            accepts.
        resolution: A key of DEFAULT_RESOLUTION's family, or a value
            _normalise_resolution accepts.
        log: Optional callback invoked with progress messages.
        want_matte: Whether to also write a MATTE when the still keys.

    Returns:
        A (fill_path, matte_path) tuple. `matte_path` is None when
        `want_matte` is False or the still does not key.

    Raises:
        PhotoError: The file is unsupported, missing, or fails to
            encode.
    """
    say: Callable[[str], None] = log if callable(log) else _noop_log

    src = Path(src)
    # Format before existence: "this format is not accepted" is the
    # useful message for a wrong upload, and it does not depend on the
    # file landing.
    if not is_supported(src.name):
        ext = src.suffix.lower() or "(none)"
        if ext in IMAGE_EXTS:
            hint = ("pillow-heif is not installed on this box"
                    if ext in (".heic", ".heif")
                    else "no decoder for it is installed on this box")
            raise PhotoError(f"{ext} stills are not supported here: {hint}.")
        raise PhotoError(f"{ext} is not an image format this service accepts.")
    if not src.is_file():
        raise PhotoError(f"{src.name}: file not found.")

    mode = _normalise_fit_mode(fit_mode)
    n_frames = _n_frames(duration)

    img = _load_oriented(src, say)
    # Whether this still keys is a property of the source, decided
    # before any padding is added, so that fit-mode bars cannot invent
    # transparency.
    keys = _alpha_band(img) is not None
    raster_w, raster_h = _resolve_raster(resolution, img.width, img.height, say)
    frame = _compose(
        img, raster_w, raster_h, mode, pad_alpha=0 if keys else 255,
    )
    fill_bytes, matte_bytes = _frame_bytes(frame)

    if not want_matte:
        matte_bytes = None

    tmp_dir = Path(tmp_dir)
    tmp_dir.mkdir(parents=True, exist_ok=True)
    stem = _safe_stem(src)
    fill_path = tmp_dir / f"{stem} PIC FILL.mov"
    matte_path = tmp_dir / f"{stem} PIC MATTE.mov" if matte_bytes else None

    est = len(fill_bytes) * n_frames * (2 if matte_bytes else 1)
    say(f"[Photo] {src.name}: {img.width}x{img.height} -> "
        f"{raster_w}x{raster_h} "
        f"({mode}), {n_frames} frames at {gfx_core.CAPTION_FPS} fps "
        f"({n_frames / float(gfx_core.CAPTION_FPS):.2f}s)"
        + (", with matte" if matte_bytes else ""))
    if est > WARN_INTERMEDIATE_BYTES:
        say(f"[Photo] Warning: the lossless intermediate will be roughly "
            f"{est / (1024 ** 3):.1f} GB. Check free space in {tmp_dir}.")

    streams: list[tuple[bytes, object, object]] = []
    try:
        proc, err = _spawn(fill_path, raster_w, raster_h)
        streams.append((fill_bytes, proc, err))
        if matte_bytes and matte_path is not None:
            proc_m, err_m = _spawn(matte_path, raster_w, raster_h)
            streams.append((matte_bytes, proc_m, err_m))
    except Exception as exc:  # noqa: BLE001
        for _payload, proc, err in streams:
            try:
                proc.kill()
            except Exception:  # noqa: BLE001
                pass
            _drain(err)
        raise PhotoError(f"Could not start the encoder: {exc}") from exc

    _write_streams(streams, n_frames)

    for path in (fill_path, matte_path):
        if path is None:
            continue
        if not path.is_file() or path.stat().st_size <= 0:
            raise PhotoError(f"The encoder produced no output for {path.name}.")

    return fill_path, matte_path


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def prepare_still(
    src: Path,
    tmp_dir: Path,
    *,
    duration: float = DEFAULT_STILL_SECS,
    fit_mode: str = DEFAULT_FIT_MODE,
    resolution: str = DEFAULT_RESOLUTION,
    log: Optional[Callable[[str], None]] = None,
) -> Path:
    """Renders a still as a lossless qtrle .mov held for `duration` seconds.

    The result is the same kind of intermediate the graphics renderers
    produce - RGB, 25 fps, one identical frame repeated - so
    ``app/encode.py`` takes it down the identical broadcast path.
    Transparency is composited over black; use
    :func:`prepare_still_pair` when the key matters.

    Args:
        src: Path to the uploaded still.
        tmp_dir: Directory the lossless intermediate is written to.
        duration: Seconds to hold the still, floored at 1.0 to match
            the desktop MOPS Converter application's floor; the
            still's own container duration is irrelevant.
        fit_mode: "fit" (whole image visible, padded black) or "fill"
            (scaled up and centre-cropped to fill the raster).
        resolution: "1440x1080", "1920x1080", "3840x2160 (4K)", or
            "Source". 1440 composes in a 1920x1080 working space
            because the anamorphic squeeze belongs to the encode.
            "Source" returns the still's own raster, legalised to an
            even width and a height that is a multiple of 4, and
            capped at UHD. AVC-Intra output from a Source-resolution
            still is the encoder's problem: encode.py must scale and
            pad to 1440x1080, exactly as the desktop MOPS Converter
            application does.
        log: Optional callback invoked with progress messages.

    Returns:
        Path to the rendered FILL .mov.

    Raises:
        PhotoError: With a message intended for the end user.
    """
    fill, _matte = _prepare(src, tmp_dir, duration, fit_mode, resolution, log,
                            want_matte=False)
    return fill


def prepare_still_pair(
    src: Path,
    tmp_dir: Path,
    *,
    duration: float = DEFAULT_STILL_SECS,
    fit_mode: str = DEFAULT_FIT_MODE,
    resolution: str = DEFAULT_RESOLUTION,
    log: Optional[Callable[[str], None]] = None,
) -> tuple[Path, Optional[Path]]:
    """As :func:`prepare_still`, but also writes a MATTE when the still keys.

    A still with real transparency is a legitimate graphic, so it gets
    the FILL/MATTE pair convention: the fill is the picture over black,
    the matte is its alpha replicated to R, G, and B. Both come from
    the same composed frame and are written frame-for-frame together,
    so they cannot misalign.

    Args:
        src: Path to the uploaded still.
        tmp_dir: Directory the lossless intermediate is written to.
        duration: Seconds to hold the still; see :func:`prepare_still`.
        fit_mode: "fit" or "fill"; see :func:`prepare_still`.
        resolution: A resolution key; see :func:`prepare_still`.
        log: Optional callback invoked with progress messages.

    Returns:
        A (fill, matte) tuple. `matte` is None when the image has no
        alpha channel, and also when it has one that is fully opaque -
        an all-white matte is a full key, which is what no matte
        already means, and it is not worth a second encode.

    Raises:
        PhotoError: With a message intended for the end user.
    """
    return _prepare(src, tmp_dir, duration, fit_mode, resolution, log,
                    want_matte=True)
