"""Broadcast encode step for MOPS GFX Web.

Takes a finished lossless source (the qtrle FILL/MATTE .mov pair the
graphics renderers write, or a stills-derived clip) and produces the
delivered broadcast file.

The encoder argument lists, the AVC-Intra split pipeline, the NUT rewrap
hop, the colour-range rules, and the born-guilty delivery gate reproduce
the equivalent logic in the desktop MOPS Converter application. Where a
value below looks arbitrary, it is a literal carried over from that
application; do not simplify it without checking the source behaviour.

The AVC-Intra byte layer itself lives in avci_core and is frozen: this
module only wires it up and never inspects, rebuilds, or second-guesses
those bytes.
"""
from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import threading
from typing import Callable, Optional

from app import avci_core


# ---------------------------------------------------------------------------
# Binaries
# ---------------------------------------------------------------------------

FFMPEG_EXE = os.environ.get("MOPS_FFMPEG") or "ffmpeg"
FFPROBE_EXE = os.environ.get("MOPS_FFPROBE") or "ffprobe"


def _default_log(msg: str) -> None:
    """Writes a log line to stderr, flushing immediately."""
    print(msg, file=sys.stderr, flush=True)


# ---------------------------------------------------------------------------
# Encoder argument list
# ---------------------------------------------------------------------------
# This service is scoped to AVC-Intra Class 50 only. The encoder argument
# lists this module once carried for other formats (a near-lossless XAVC
# profile, DVCPRO HD, AVC-Intra Class 100, and an MP4 review-copy encode)
# were removed along with the FORMATS entries that used them.

# -a53cc 0 strips caption SEI to keep the slice budget full; the playout
# server requires that.
MXF_AVCINTRA_ENCODER_ARGS: list[str] = [
    "-c:v", "libx264", "-avcintra-class", "50", "-a53cc", "0",
    "-flags", "+ildct+ilme", "-top", "1",
    "-fps_mode", "cfr", "-f", "mxf",
]

MXF_AUDIO_ARGS: list[str] = ["-c:a", "pcm_s16le", "-ar", "48k", "-ac", "1"]

# Universal progressive -> 50i path. A GFX render is 25p, so this is the
# suffix chain used for it.
UNIVERSAL_SUFFIX = "fps=50,interlace=scan=tff:lowpass=0"

# Scale/pad chain matching the desktop MOPS Converter application. AVC-I
# 50's raster is locked to 1440x1080 (see FORMATS below), so this is the
# only chain ever selected - the 1920x1080 and 4K chains a multi-format
# build once needed were removed with the formats that could reach them.
SCALE_1440_CHAIN = (
    "scale=iw*sar:ih,scale=1920:1080:force_original_aspect_ratio=decrease,"
    "pad=1920:1080:(ow-iw)*0.5:(oh-ih)*0.5,scale=1440:1080,setdar=16/9"
)

DEFAULT_TIMECODE = "00:00:00:00"

# UI resolution dropdown -> raster. AVC-I 50 is raster-locked and ignores
# this value (see _resolve_raster); the dropdown and its "ignored" log
# line remain as a separate control, independent of the format picker.
RESOLUTIONS: dict[str, Optional[str]] = {
    "1440x1080": "1440x1080",
    "1920x1080": "1920x1080",
    "3840x2160 (4K)": "3840x2160",
    "Source": None,
}

SPEEDS_MXF: tuple[str, ...] = (
    "ultrafast", "superfast", "veryfast", "faster", "fast", "medium",
)


# ---------------------------------------------------------------------------
# Format table
# ---------------------------------------------------------------------------
# This service is scoped to AVC-Intra Class 50 only. It carries the
# frozen playout-server header bytes, and only a real playout test on
# the target server can validate those. FORMATS is kept a dict (rather
# than collapsing to loose module constants) because encode() and the
# other helpers below index into it by key; a single-entry table is
# still the smallest change that keeps that interface intact.
FORMATS: dict[str, dict] = {
    "AVC-I": {
        "internal": "MXF_AVCINTRA",
        "ext": ".mxf",
        "raster": "1440x1080",
        "raster_locked": True,
        "pix_fmt": "yuv420p10le",
        "label": "AVC-I  (AVC-Intra Class 50, 1440x1080 MXF, server bytes)",
        "encoder_args": MXF_AVCINTRA_ENCODER_ARGS,
        "interlaced": True,
        "patched": True,
        "force_full_range": True,
        "validated_on_linux": False,
    },
}


@dataclass
class EncodeResult:
    """Outcome of one encode() call.

    Attributes:
        path: Where the file actually is on disk. For a failed AVC-I
            gate this is the stamped name, not the clean one.
        ok: Whether the encode and delivery gate both succeeded.
        message: Human-readable status or failure detail.
        stamped: True when `path` still carries the unverified-delivery
            prefix.
        format_key: The FORMATS key this result was produced for.
    """
    path: Path
    ok: bool
    message: str
    stamped: bool
    format_key: str


# ---------------------------------------------------------------------------
# ffprobe
# ---------------------------------------------------------------------------

def probe_duration(path: Path) -> float:
    """Reads the duration of a media file with ffprobe.

    Tries the container duration first, then the first video stream's
    own duration - a qtrle MOV always carries the former, but a
    stills-derived clip written by a raw muxer may not.

    Args:
        path: Media file to probe.

    Returns:
        Duration in seconds, or 0.0 when it cannot be determined.
    """
    for args in (
        ["-show_entries", "format=duration"],
        ["-select_streams", "v:0", "-show_entries", "stream=duration"],
    ):
        cmd = [FFPROBE_EXE, "-v", "error", *args,
               "-of", "default=noprint_wrappers=1:nokey=1", str(path)]
        try:
            r = subprocess.run(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60,
            )
        except Exception:
            return 0.0
        raw = (r.stdout or b"").decode("utf-8", "replace").strip().splitlines()
        for line in raw:
            line = line.strip()
            if not line or line.upper() == "N/A":
                continue
            try:
                val = float(line)
            except ValueError:
                continue
            if val > 0:
                return val
    return 0.0


# ---------------------------------------------------------------------------
# Filter graph
# ---------------------------------------------------------------------------

def _encode_threads() -> str:
    """Returns the thread count for -threads / -filter_threads.

    Capped so a shared box running several renders at once is not
    swamped by one job.
    """
    return str(max(1, min(16, os.cpu_count() or 4)))


def _pin_range(vfilter: str, dr: str) -> str:
    """Pins in_range/out_range on every plain scale= filter.

    This stops swscale from silently shifting the colour range
    mid-chain. Two cases are intentionally skipped: a scale= that is
    already pinned, and a quoted expression whose internal commas would
    corrupt a naive insertion.

    Args:
        vfilter: A filter_complex fragment.
        dr: The range value to pin ("tv" or "pc").

    Returns:
        The fragment with in_range/out_range appended to each eligible
        scale= filter.
    """
    def _one(m: "re.Match[str]") -> str:
        tok = m.group(1)
        if "in_range" in tok or "out_range" in tok:
            return tok
        if "'" in tok or '"' in tok:
            return tok
        return tok + f":in_range={dr}:out_range={dr}"
    return re.sub(r"(?<![A-Za-z])(scale=[^,;\[\]]+)", _one, vfilter)


def _scale_chain(raster: Optional[str]) -> str:
    """Returns the scale/pad chain for the target raster.

    AVC-I 50 is raster-locked to 1440x1080 (see FORMATS), so that is
    the only value _resolve_raster ever passes in here. The 1920x1080
    and 4K chains a multi-format build once needed were removed with
    the formats that could reach them.

    Args:
        raster: Target raster string, or None to keep the source size.

    Returns:
        The filter chain, or "" to keep the source size.
    """
    if raster == "1440x1080":
        return SCALE_1440_CHAIN
    return ""


def _build_vfilter(spec: dict, raster: Optional[str]) -> str:
    """Builds the video filter_complex expression for one format.

    Every scale= is pinned tv:tv, then AVC-I 50 (force_full_range)
    appends a final scale=in_range=tv:out_range=pc.

    Args:
        spec: The FORMATS entry for the target format.
        raster: Target raster string, or None to keep the source size.

    Returns:
        A filter_complex expression mapping [0:v] to [out].
    """
    parts = [p for p in (
        _scale_chain(raster),
        UNIVERSAL_SUFFIX if spec["interlaced"] else "",
    ) if p]
    body = ",".join(parts)
    body = _pin_range(body, "tv")
    if spec["force_full_range"]:
        expand = "scale=in_range=tv:out_range=pc"
        body = f"{body},{expand}" if body else expand
    if not body:
        body = "null"
    return f"[0:v]{body}[out]"


def _silent_mxf_audio(duration_sec: float) -> tuple[str, list[str]]:
    """Builds eight mono silent PCM tracks for the playout audio layout.

    A GFX/stills source has no audio at all, so this generates eight
    separate mono silent outputs, never one 8-channel stream. Each is
    its own anullsrc lavfi source inside the filter graph, trimmed to
    the video duration.

    Args:
        duration_sec: Video duration in seconds, or <= 0 when unknown.

    Returns:
        A tuple of (filter_complex fragment, list of -map arguments
        for the eight silent tracks).
    """
    frags: list[str] = []
    maps: list[str] = []
    for i in range(8):
        lbl = f"sil{i}"
        if duration_sec > 0:
            frags.append(
                f"anullsrc=r=48000:cl=mono,atrim=end={duration_sec:.6f},"
                f"asetpts=PTS-STARTPTS[{lbl}]"
            )
        else:
            # No usable duration: leave anullsrc unbounded and let
            # -shortest (added by the caller) cut it at end of video.
            frags.append(
                f"anullsrc=r=48000:cl=mono,asetpts=PTS-STARTPTS[{lbl}]"
            )
        maps += ["-map", f"[{lbl}]"]
    return ";".join(frags), maps


def _strip_output_format(args: list[str]) -> list[str]:
    """Removes any "-f <value>" pair from an encoder argument list.

    The split pipeline pipes raw h264 between processes instead of
    muxing a container directly, so the encode stage must not request
    one.

    Args:
        args: An encoder argument list.

    Returns:
        The argument list with every "-f <value>" pair removed.
    """
    out: list[str] = []
    i = 0
    while i < len(args):
        if args[i] == "-f":
            i += 2
            continue
        out.append(args[i])
        i += 1
    return out


# ---------------------------------------------------------------------------
# Subprocess plumbing
# ---------------------------------------------------------------------------

_TAIL_LINES = 40
_MSG_LINES = 20


def _fmt_cmd(cmd: list[str]) -> str:
    """Formats an argument list as a shell-quoted string for logging."""
    return shlex.join(str(c) for c in cmd)


def _drain(
    stream, tail: list[str], log: Callable[[str], None], tag: str,
) -> None:
    """Collects a process's stderr, keeping only the last _TAIL_LINES.

    Args:
        stream: The process's stderr pipe.
        tail: List to append each line to; trimmed to _TAIL_LINES
            entries.
        log: Callback invoked with a tagged copy of each line.
        tag: Prefix used in the log line, or "" to skip logging.
    """
    try:
        for raw in iter(stream.readline, b""):
            line = raw.decode("utf-8", "replace").rstrip()
            if not line:
                continue
            tail.append(line)
            if len(tail) > _TAIL_LINES:
                tail.pop(0)
            if tag:
                log(f"[{tag}] {line}")
    except Exception:
        pass
    finally:
        try:
            stream.close()
        except Exception:
            pass


def _tail_message(prefix: str, *tails: list[str]) -> str:
    """Appends the last combined lines of one or more tails to a message.

    Args:
        prefix: The message to lead with.
        *tails: One or more line lists to concatenate, in order.

    Returns:
        `prefix` unchanged when every tail is empty, otherwise `prefix`
        followed by the last _MSG_LINES lines across all tails
        combined.
    """
    lines: list[str] = []
    for t in tails:
        lines += t
    if not lines:
        return prefix
    return prefix + "\n" + "\n".join(lines[-_MSG_LINES:])


# ---------------------------------------------------------------------------
# AVC-I split pipeline
# ---------------------------------------------------------------------------
# A single-command ffmpeg runner is not used here: AVC-I 50 always runs
# through the split pipeline below (_run_avci_split), never a single
# command.

def _nut_rewrap_split(
    mux_cmd: list[str],
) -> tuple[Optional[list[str]], Optional[list[str]]]:
    """Splits a mux command's raw input into a rewrap hop plus a mux.

    A raw Annex-B elementary stream carries no timestamps, so the muxer
    cannot interleave video against audio and holds the whole video in
    memory to end of stream. Rewrapping it to NUT first gives the mux
    container timestamps to interleave against, so it stays flat
    instead. Returns (None, None) when the expected video-input pattern
    is absent, in which case the caller keeps the original two-process
    topology; the stream-patch stage is unaffected either way.

    Args:
        mux_cmd: The mux command as built by _build_avci_split.

    Returns:
        A (rewrap_cmd, new_mux_cmd) tuple, or (None, None) when the
        input pattern this rewrite expects is not present.
    """
    try:
        i = mux_cmd.index("pipe:0")
    except ValueError:
        return None, None
    if not (i >= 5 and mux_cmd[i - 1] == "-i" and mux_cmd[i - 2] == "h264"
            and mux_cmd[i - 3] == "-f" and mux_cmd[i - 5] == "-r"):
        return None, None
    rate = mux_cmd[i - 4]
    new_mux = (
        list(mux_cmd[:i - 5]) + ["-f", "nut", "-i", "pipe:0"]
        + list(mux_cmd[i + 1:])
    )
    rewrap = [FFMPEG_EXE, "-hide_banner", "-loglevel", "error",
              "-r", rate, "-f", "h264", "-i", "pipe:0",
              "-c", "copy", "-f", "nut", "pipe:1"]
    return rewrap, new_mux


def _with_interleave_delta(mux_cmd: list[str]) -> list[str]:
    """Inserts -max_interleave_delta 0 before the output -f flag.

    Stops the muxer force-flushing audio out of order.

    Args:
        mux_cmd: The mux command to patch.

    Returns:
        The command with -max_interleave_delta 0 inserted, or
        unchanged when it is already present.
    """
    if "-max_interleave_delta" in mux_cmd:
        return list(mux_cmd)
    out = list(mux_cmd)
    fidx = [i for i, a in enumerate(out) if a == "-f"]
    if fidx:
        out[fidx[-1]:fidx[-1]] = ["-max_interleave_delta", "0"]
        return out
    return out + ["-max_interleave_delta", "0"]


def _build_avci_split(
    src: Path, out_path: Path, vfilter: str, duration_sec: float,
) -> tuple[list[str], list[str]]:
    """Builds the (encode, mux) command pair for AVC-Intra Class 50.

    The encode command writes raw Annex-B H.264 to stdout (no -f mxf);
    the mux command reads the patched stream back on stdin and muxes
    the final MXF with eight silent PCM tracks.

    Args:
        src: Lossless source file.
        out_path: Destination MXF path.
        vfilter: The video filter_complex expression to apply.
        duration_sec: Source duration in seconds, or <= 0 when unknown.

    Returns:
        A (vcmd, mcmd) tuple of argument lists.
    """
    threads = _encode_threads()

    # -nostats: the carriage-return progress line would otherwise
    # arrive as one unbounded "line" on stderr, which the drain thread
    # has to hold in memory.
    vcmd = [FFMPEG_EXE, "-strict", "experimental", "-hide_banner", "-nostats"]
    vcmd += ["-threads", threads, "-hwaccel", "none"]
    vcmd += ["-filter_threads", threads, "-filter_complex_threads", threads]
    vcmd += ["-i", str(src)]
    vcmd += _strip_output_format(MXF_AVCINTRA_ENCODER_ARGS)
    vcmd += ["-pix_fmt", "yuv420p10le"]
    vcmd += ["-filter_complex", vfilter]
    vcmd += ["-map", "[out]", "-an", "-f", "h264", "pipe:1"]

    audio_frag, audio_maps = _silent_mxf_audio(duration_sec)

    # The source has no audio, so the mux takes only one input: the
    # patched video on the pipe. The silent tracks are lavfi sources
    # inside the filter graph, so there is nothing to map from input 0.
    mcmd = [
        FFMPEG_EXE, "-strict", "experimental", "-hide_banner", "-loglevel",
        "error",
    ]
    mcmd += ["-r", "25", "-f", "h264", "-i", "pipe:0"]
    mcmd += ["-filter_complex", audio_frag]
    mcmd += ["-map", "0:v:0"] + audio_maps
    mcmd += ["-c:v", "copy"] + MXF_AUDIO_ARGS
    mcmd += ["-field_order", "tt", "-aspect", "16:9", "-color_range", "tv",
             "-timecode", DEFAULT_TIMECODE]
    if duration_sec <= 0:
        mcmd += ["-shortest"]
    mcmd += ["-f", "mxf", "-y", str(out_path)]
    return vcmd, mcmd


def _run_avci_split(
    vcmd: list[str], mcmd: list[str], uid_seed: Optional[bytes],
    log: Callable[[str], None],
) -> tuple[bool, str]:
    """Runs encode -> in-flight byte patch -> optional rewrap -> mux.

    The patch runs on its own thread, pumping the encoder's stdout
    through avci_core._avci_stream_patch into the next process's
    stdin. Memory stays flat at roughly one access unit regardless of
    clip length.

    Args:
        vcmd: The encode command from _build_avci_split.
        mcmd: The mux command from _build_avci_split.
        uid_seed: Per-job seed for the AVC-I padding UID, or None for a
            random one.
        log: Callback invoked with progress and diagnostic lines.

    Returns:
        A (ok, message) tuple.
    """
    mcmd = _with_interleave_delta(mcmd)
    rewrap_cmd, nut_mux = _nut_rewrap_split(mcmd)
    if nut_mux is not None:
        mcmd = nut_mux

    log("[AVC-I] inline build - encode -> stream-patch -> mux (server "
        "bytes built during encode)")
    log(f"CMD(enc): {_fmt_cmd(vcmd)}")
    if rewrap_cmd is not None:
        log(f"CMD(rewrap): {_fmt_cmd(rewrap_cmd)}")
    log(f"CMD(mux): {_fmt_cmd(mcmd)}")

    enc_err: list[str] = []
    mux_err: list[str] = []
    rw_err: list[str] = []
    patch_err: list[str] = []
    p1 = p2 = p3 = None

    try:
        try:
            p1 = subprocess.Popen(
                vcmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            )
            if rewrap_cmd is not None:
                p3 = subprocess.Popen(
                    rewrap_cmd, stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                )
                p2 = subprocess.Popen(
                    mcmd, stdin=p3.stdout, stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE,
                )
                # Parent copy; EOF must reach the mux when the rewrap exits.
                p3.stdout.close()
            else:
                p2 = subprocess.Popen(
                    mcmd, stdin=subprocess.PIPE,
                    stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                )
        except FileNotFoundError:
            return False, f"ffmpeg not found: {FFMPEG_EXE}"
        except Exception as exc:
            return False, f"AVC-I pipeline failed to start: {exc}"

        sink = p3.stdin if p3 is not None else p2.stdin
        header = avci_core._avci_build_patch_header(uid_seed)

        def _pump() -> None:
            try:
                avci_core._avci_stream_patch(
                    p1.stdout.read, sink.write, header=header,
                )
            except Exception as exc:
                patch_err.append(f"stream patch aborted: {exc}")
            finally:
                # The sink must be closed on every path or the mux
                # waits forever.
                try:
                    p1.stdout.close()
                except Exception:
                    pass
                try:
                    sink.close()
                except Exception:
                    pass

        threads_ = [
            threading.Thread(
                target=_drain, args=(p1.stderr, enc_err, log, ""),
                daemon=True,
            ),
            threading.Thread(
                target=_drain, args=(p2.stderr, mux_err, log, "mux"),
                daemon=True,
            ),
            threading.Thread(target=_pump, daemon=True),
        ]
        if p3 is not None:
            threads_.append(threading.Thread(
                target=_drain, args=(p3.stderr, rw_err, log, "rewrap"),
                daemon=True,
            ))
        for t in threads_:
            t.start()
        for t in threads_:
            t.join()

        rc1 = p1.wait()
        rc3 = p3.wait() if p3 is not None else 0
        rc2 = p2.wait()

        if patch_err:
            return False, _tail_message(patch_err[0], enc_err, rw_err, mux_err)
        if rc1 or rc2 or rc3:
            return False, _tail_message(
                f"AVC-I pipeline returned rc={rc1}/{rc3}/{rc2}",
                enc_err, rw_err, mux_err,
            )
        return True, "encoded"
    finally:
        for proc in (p1, p2, p3):
            try:
                if proc is not None and proc.poll() is None:
                    proc.kill()
            except Exception:
                pass


def _avci_gate(
    stamped: Path, clean: Path, log: Callable[[str], None],
) -> tuple[bool, str, Path]:
    """Born-guilty delivery gate for one AVC-Intra output.

    The file was written under the unverified prefix; it only loses
    that prefix if _avci_verify_header passes a full scan of every
    SEI1 occurrence in the file. A failure leaves the file stamped on
    disk: nothing here ever renames a file to its clean name on
    anything less than a pass, so an AVC-Intra MXF that has not been
    byte-verified must never look deliverable.

    Args:
        stamped: The as-written path, under the unverified prefix.
        clean: The delivery path this file is renamed to on a pass.
        log: Callback invoked with progress and diagnostic lines.

    Returns:
        A (ok, message, path) tuple. `path` is `clean` on a pass, or
        `stamped` when the gate fails.
    """
    # Belt and braces: if anything wrote the clean name, stamp it now.
    # This is a no-op on an already-stamped path.
    stamped = Path(avci_core._avci_stamp_unverified(str(stamped)))

    ok_fin, msg_fin = avci_core._mxf_is_finalised(str(stamped))
    if not ok_fin:
        log(f"[AVC-I] MXF finalisation check: {msg_fin}")
    ok_id, msg_id = avci_core._is_avci50_file(str(stamped))
    if not ok_id:
        log(f"[AVC-I] Class 50 identity check: {msg_id}")

    result = avci_core._avci_verify_header(str(stamped), log, full_scan=True)
    ok = bool(result[0])
    msg = str(result[-1]) if len(result) > 1 else ""

    if not ok:
        log(f"[AVC-I] HEADER VERIFY FAILED - file left stamped: {stamped.name}")
        return False, f"header verify failed: {msg}", stamped

    if not avci_core._avci_strip_unverified_prefix(str(stamped), str(clean)):
        log(f"[AVC-I] verify passed but the rename to '{clean.name}' failed - "
            f"file left stamped")
        return False, "header verified but the delivery rename failed", stamped

    log(f"[AVC-I] header verified - delivered as {clean.name}")
    return True, msg or "header verified", clean


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------
# A single-command builder for non-byte-patched formats is not used
# here: AVC-I 50 always takes the byte-patched split path in encode()
# below.

def _resolve_raster(
    spec: dict, resolution: str, fmt_key: str, log: Callable[[str], None],
) -> Optional[str]:
    """Resolves the target raster for one format and requested resolution.

    Args:
        spec: The FORMATS entry for the target format.
        resolution: A key of RESOLUTIONS, or an unrecognised value.
        fmt_key: The FORMATS key, used only for log messages.
        log: Callback invoked when the request is ignored or invalid.

    Returns:
        The raster string, or None to keep the source size.
    """
    if spec["raster_locked"]:
        wanted = RESOLUTIONS.get(resolution, spec["raster"])
        if wanted != spec["raster"]:
            log(f"[{fmt_key}] resolution '{resolution}' ignored - this "
                f"format is locked to {spec['raster']}")
        return spec["raster"]
    if resolution not in RESOLUTIONS:
        log(f"[{fmt_key}] unknown resolution '{resolution}' - using "
            f"{spec['raster']}")
        return spec["raster"]
    return RESOLUTIONS[resolution]


def _resolve_speed(
    spec: dict, speed: str, fmt_key: str, log: Callable[[str], None],
) -> str:
    """Validates the requested speed against SPEEDS_MXF.

    AVC-Intra has no -preset (see MXF_AVCINTRA_ENCODER_ARGS), so the
    resolved value is not threaded into the encoder command; this is
    input hygiene only, so a bogus value from a caller is logged rather
    than silently accepted and ignored.

    Args:
        spec: The FORMATS entry for the target format; not used by
            this function.
        speed: The requested libx264 preset name.
        fmt_key: The FORMATS key, used only for log messages.
        log: Callback invoked when the request is invalid.

    Returns:
        `speed` when valid, otherwise "ultrafast".
    """
    if speed in SPEEDS_MXF:
        return speed
    log(f"[{fmt_key}] speed '{speed}' is not valid - using 'ultrafast'")
    return "ultrafast"


def encode(
    src: Path,
    out_dir: Path,
    base_name: str,
    fmt_key: str,
    *,
    speed: str = "ultrafast",
    resolution: str = "1440x1080",
    log: Callable[[str], None] = _default_log,
    uid_seed: Optional[bytes] = None,
) -> EncodeResult:
    """Encodes one lossless source into the delivered broadcast file.

    AVC-I output is written under the unverified prefix and only
    renamed to `base_name` once its header bytes verify. A failed gate
    returns ok=False with the stamped path; the file is not deleted,
    so it can be inspected.

    Args:
        src: Lossless input (a qtrle FILL/MATTE .mov, or a stills
            clip).
        out_dir: Directory the delivered file is written to.
        base_name: Filename stem; the format supplies the extension.
        fmt_key: A key of FORMATS.
        speed: libx264 preset; ignored by formats whose encoder has
            none.
        resolution: A key of RESOLUTIONS; ignored by locked-raster
            formats.
        log: Callback invoked with progress and diagnostic lines.
        uid_seed: Per-job seed for the AVC-I padding UID. Pass the
            same seed for the FILL and MATTE of one graphic so the
            pair carries one value.

    Returns:
        An EncodeResult describing the outcome.
    """
    src = Path(src)
    out_dir = Path(out_dir)

    spec = FORMATS.get(fmt_key)
    if spec is None:
        return EncodeResult(out_dir / base_name, False,
                            f"unknown format '{fmt_key}' (expected one of "
                            f"{', '.join(FORMATS)})", False, fmt_key)
    if not src.is_file():
        return EncodeResult(out_dir / base_name, False,
                            f"source does not exist: {src}", False, fmt_key)

    try:
        out_dir.mkdir(parents=True, exist_ok=True)
    except Exception as exc:
        return EncodeResult(
            out_dir / base_name, False,
            f"cannot create output directory: {exc}", False, fmt_key,
        )

    speed = _resolve_speed(spec, speed, fmt_key, log)
    raster = _resolve_raster(spec, resolution, fmt_key, log)
    vfilter = _build_vfilter(spec, raster)
    duration_sec = probe_duration(src)
    if duration_sec <= 0:
        log(f"[{fmt_key}] could not read a duration from {src.name} - "
            f"silent tracks will be cut with -shortest")

    clean = out_dir / f"{base_name}{spec['ext']}"

    # AVC-I 50 is the only format left and it is always byte-patched
    # ("patched": True in FORMATS above); the single-command builders
    # for the non-patched formats this used to branch to (AVC-I 100,
    # XAVC, DVCPRO HD, MP4) were removed along with those FORMATS
    # entries.
    assert spec["patched"], f"unreachable: '{fmt_key}' is not byte-patched"

    # Born-guilty: ffmpeg writes straight to the stamped name so a
    # clean name never exists on disk, not even briefly.
    stamped = Path(avci_core._avci_stamped_name(str(clean)))
    vcmd, mcmd = _build_avci_split(src, stamped, vfilter, duration_sec)
    ok, msg = _run_avci_split(vcmd, mcmd, uid_seed, log)
    if not ok:
        return EncodeResult(stamped, False, msg, True, fmt_key)
    gate_ok, gate_msg, final_path = _avci_gate(stamped, clean, log)
    return EncodeResult(final_path, gate_ok, gate_msg, not gate_ok, fmt_key)
