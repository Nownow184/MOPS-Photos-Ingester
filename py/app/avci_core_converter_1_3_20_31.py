"""AVC-Intra byte layer taken from the desktop MOPS Converter v1.3.20.31 (27 Nov 2026).

Everything after the BEGIN VERBATIM banners is copied, byte for byte, from the Converter's own files
(shared/avci_mxf.py, converter/avci_mxf.py, plus three helper definitions from shared/cut_points.py and
shared/naming.py that the verifier calls). Nothing below the banners is edited, retyped or reordered
inside a function. The SPS/PPS/SEI constants are the frozen playout-server bytes.

This module replaces app/avci_core.py at run time (see py-worker.js, AVCI_CORE_FILE): the Converter's
code expects the names below to exist in its namespace because the Converter runs all of its part
files as one module; this header supplies them. It is the only text not generated.

Run-time facts in the browser (Pyodide): there is no ffprobe and no OS process, so _is_avci50_file()
cannot identify the video (it returns (False, ...) and encode.py only logs that result, it does not
gate on it); Windows file locking (_avci_lock_no_move) returns None on this platform, as it does on
Linux; mmap and file reads work on the in-memory file system.
"""

from __future__ import annotations

import base64
import collections
import ctypes
import hashlib
import json
import mmap
import os
import re
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

FFMPEG_EXE = os.environ.get("MOPS_FFMPEG") or "ffmpeg"
FFPROBE_EXE = os.environ.get("MOPS_FFPROBE") or "ffprobe"


# ============================================================================
# BEGIN VERBATIM: helper definitions from shared/cut_points.py (byte-reader keys used by the structural verifier)
# ============================================================================

_CP_SYS_KEY    = bytes.fromhex("060e2b34020501010d01030104010100")


_CP_PMD_PREF14 = bytes.fromhex("060e2b34024301010d0103010401")


_CP_FILL13     = bytes.fromhex("060e2b34010101020301021001")


def _cp_read_ber(f):
    """Reads a BER length at the current position of an open binary file.

    Returns:
        (length, lensz), or (None, 0) at EOF.
    """
    b0 = f.read(1)
    if not b0:
        return None, 0
    x = b0[0]
    if x < 0x80:
        return x, 1
    n = x & 0x7f
    raw = f.read(n)
    if len(raw) < n:
        return None, 0
    return int.from_bytes(raw, "big"), 1 + n




# ============================================================================
# BEGIN VERBATIM: helper definition from shared/naming.py (rename with retry, used by the stamp/strip helpers)
# ============================================================================

def _rename_output_retry(src: str, dst: str, tries: int, wait_s: float = 1.0) -> str:
    """Renames a finished output, retrying while another reader holds it open.

    A reader is a preview grab or a scanner.

    Returns:
        '' once renamed, else the last error text.
    """
    tries = max(1, int(tries))
    err = ""
    for i in range(tries):
        try:
            os.rename(src, dst)
            return ""
        except PermissionError as e:
            err = str(e)
            if i + 1 < tries:
                time.sleep(wait_s * (i + 1))
        except OSError as e:
            return str(e)
    return err




# ============================================================================
# BEGIN VERBATIM: shared/avci_mxf.py (whole file, unmodified)
# ============================================================================

# MOPS shared part: AVC-I stream patching, MXF verification and delivery (byte level).
# Used by both apps; keep this file byte-identical in the Converter and Manager folders.
# Executed in order into the app's namespace by the entry file (see _MOPS_PARTS there).

# Rewrites each frame's header bytes to the standard AVC-Intra 50 layout;
# do not change these bytes. The patch streams, so long files never load
# fully into memory.
import base64 as _avci_b64

import struct as _avci_struct

_AVCI_V8_BLOB_B64 = (
    "BgAAAAAAAAEJEPoAAAAAAAABZ24QKKbUIDIzDHEYiGIQGRmGOIxEMCECVk5uYYc+c02YDAMGnAtz5sC1GGMNOeBbAtTGGRp5jDI0"
    "JPAWgRP3/4ACAAHxgICAoAAAAwAgAAAGUIAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAEAAAAAAAFo7jESEQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAG"
    "AAAAAAAAAQyA+gEAAAAAAAEGBf/y90k+s9QAR5aGhslwe2Q3KlVNSUQT/wAA/wAA/xT/////////YP////8CEP//////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "//////////////////////////////////////////////////////////////////////////////////////////+AACIAAAAA"
    "AAEGBf////////////////////////////+q90k+s9QAR5aGhslwe2Q3KlZBTkP/////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////////////////////"
    "//////////////////////////////////////////+AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAA="
)


def _avci_load_consts():
    blob = _avci_b64.b64decode(_AVCI_V8_BLOB_B64)
    off = 0
    parts = []
    while off < len(blob):
        (ln,) = _avci_struct.unpack_from("<I", blob, off)
        off += 4
        parts.append(blob[off:off + ln])
        off += ln
    return parts


(_AVCI_SRV_AUD, _AVCI_SRV_SPS, _AVCI_SRV_PPS,
 _AVCI_UNUSED_A, _AVCI_UNUSED_B, _AVCI_VANC_SEI) = _avci_load_consts()


# Default patch header: SPS/PPS in their own access unit with a second AUD
# (standard AVC-Intra layout).
_AVCI_SRV_SEI1 = base64.b64decode(
    "AAAAAQYF//L3ST6z1ABHloaGyXB7ZDcqVU1JRBP/AAD/AAD/FP8AAP8AAP9g/wAA/wIA/2P/AAD/AAD/ZP8AAP8AAP9i/wAM/wAA/2P//4D/gMD//////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////4A=")

_AVCI_PATCH_HEADER = (_AVCI_SRV_AUD + _AVCI_SRV_SPS + _AVCI_SRV_PPS +
                      _AVCI_SRV_AUD + _AVCI_SRV_SEI1 + _AVCI_VANC_SEI)

_AVCI_SC = b"\x00\x00\x01"


# This 45-byte window is the only per-file value in the header. Keep its
# length exact and its bytes in 0x04-0xFF, or a false start code can split
# the NAL.
_AVCI_OWN_IDENTITY = False  # Keep False without explicit approval.


                                 # The per-file identity code below stays in
                                 # place but dormant; set _AVCI_OWN_IDENTITY
                                 # True to re-enable it.
_AVCI_IDENT_LO, _AVCI_IDENT_HI = 38, 82       # inclusive, within _AVCI_SRV_SEI1


# A per-file value in the unused SEI padding (offsets 83-114, 32 bytes) is
# playout-safe PROVIDED it stays constant across every frame of a file and
# the 38-82 identity window above is untouched. This mechanism is gated
# independently of _AVCI_OWN_IDENTITY and never fires while that flag is on.
_AVCI_UID_ENABLED = True

_AVCI_UID_LO, _AVCI_UID_HI = 83, 114           # inclusive, within _AVCI_SRV_SEI1


def _avci_no_emulation(nal):
    """True if nal carries no forbidden 00 00 0x sequence (start code excluded)."""
    for i in range(4, len(nal) - 2):
        if nal[i] == 0 and nal[i + 1] == 0 and nal[i + 2] <= 3:
            return False
    return True


def _avci_make_identity_sei1(seed=None):
    """Returns a per-file identity SEI1 with the same byte length as the reference."""
    n = _AVCI_IDENT_HI - _AVCI_IDENT_LO + 1
    for _ in range(8):
        raw = hashlib.sha256(b"MOPS-identity-v1|" +
                             (seed if seed is not None else os.urandom(16))).digest()
        while len(raw) < n:
            raw += hashlib.sha256(raw).digest()
        block = bytes(4 + (b % 252) for b in raw[:n])      # forced into 0x04..0xFF
        out = bytearray(_AVCI_SRV_SEI1)
        out[_AVCI_IDENT_LO:_AVCI_IDENT_HI + 1] = block
        out = bytes(out)
        if len(out) == len(_AVCI_SRV_SEI1) and _avci_no_emulation(out):
            return out
        seed = None                                        # reseed and retry
    return _AVCI_SRV_SEI1                                  # fail safe, never reached


def _avci_make_padding_uid(seed=None):
    """Returns SEI1 carrying a per-file value in the unused padding (83-114).

    Playout-verified safe only when held constant across every frame of a file.
    Never touches the frozen 38-82 identity window.
    """
    n = _AVCI_UID_HI - _AVCI_UID_LO + 1
    for _ in range(8):
        raw = hashlib.sha256(b"MOPS-padding-uid-v1|" +
                             (seed if seed is not None else os.urandom(32))).digest()
        while len(raw) < n:
            raw += hashlib.sha256(raw).digest()
        block = bytes(4 + (b % 252) for b in raw[:n])      # forced into 0x04..0xFF
        out = bytearray(_AVCI_SRV_SEI1)
        out[_AVCI_UID_LO:_AVCI_UID_HI + 1] = block
        out = bytes(out)
        if len(out) == len(_AVCI_SRV_SEI1) and _avci_no_emulation(out):
            return out
        seed = None                                        # reseed and retry
    return _AVCI_SRV_SEI1                                  # fail safe: no UID written


def _avci_build_patch_header(seed=None):
    """Returns the per-file patch header.

    Returns the reference constant when both per-file mechanisms are disabled.
    _AVCI_OWN_IDENTITY (38-82) takes priority and must stay False.
    """
    if _AVCI_OWN_IDENTITY:
        sei1 = _avci_make_identity_sei1(seed)
    elif _AVCI_UID_ENABLED:
        sei1 = _avci_make_padding_uid(seed)
    else:
        sei1 = _AVCI_SRV_SEI1
    hdr = (_AVCI_SRV_AUD + _AVCI_SRV_SPS + _AVCI_SRV_PPS +
           _AVCI_SRV_AUD + sei1 + _AVCI_VANC_SEI)
    if len(hdr) != len(_AVCI_PATCH_HEADER):    # length must never change
        return _AVCI_PATCH_HEADER
    return hdr


# The padding value must stay constant across every frame of a file; that is the
# only shape playout has confirmed. A stitch builds one header per clip, so
# without a shared seed clip 2 onward fails its own verify. The helpers below
# hold one seed per job and check whether a temp carries it.
def _avci_uid_from_seed(seed):
    """Returns the 83-114 padding bytes for a job seed, or None.

    None when no per-file value is in play (no seed given, or the mechanism is
    off).
    """
    if seed is None or _AVCI_OWN_IDENTITY or not _AVCI_UID_ENABLED:
        return None
    return _avci_make_padding_uid(seed)[_AVCI_UID_LO:_AVCI_UID_HI + 1]


def _avci_file_uid(mxf_path):
    """Returns the 83-114 padding bytes of a file's first SEI1, or None.

    None when they cannot be read. Read-only and memory-mapped; never decodes.
    The search is bounded to the head of the file, where the first frame sits.
    """
    import mmap as _mmap
    try:
        with open(mxf_path, "rb") as _f:
            _mm = _mmap.mmap(_f.fileno(), 0, access=_mmap.ACCESS_READ)
            try:
                _end = min(_mm.size(), 32 * 1024 * 1024)
                _p = _mm.find(_AVCI_SRV_SEI1[:20], 0, _end)
                if _p < 0 or _p + len(_AVCI_SRV_SEI1) > _mm.size():
                    return None
                return bytes(_mm[_p + _AVCI_UID_LO:_p + _AVCI_UID_HI + 1])
            finally:
                _mm.close()
    except Exception:
        return None


def _avci_temp_uid_matches(mxf_path, uid_seed):
    """True if a built temp already carries this job's own padding value.

    Re-patching it would then change nothing. Fails closed: an unreadable
    value returns False, so the temp is not trusted.
    """
    _want = _avci_uid_from_seed(uid_seed)
    if _want is None:
        return True
    return _avci_file_uid(mxf_path) == _want


# The stream patcher is NOT idempotent: over frames that already carry the
# server header it prepends a second one (AUD SPS PPS twice per frame), which
# plays as black picture with a noisy top line on the playout server. The
# patcher is locked, so the decision to call it is the only guard. A temp from
# an earlier job reads as a mismatch; re-encode it, never patch it again.
def _avci_temp_reuse_verdict(mxf_path, uid_seed):
    """Returns what to do with an existing AVC-I temp MXF before a job reuses it.

    "patch"   - frames carry no server header yet: patch once. The ONLY verdict that may call the patcher. A fresh temp lands here (its identity SEI is still unpersonalised); a second patch would duplicate the header.
    "reuse"   - header present and this job's own identity: patch nothing.
    "rebuild" - header present but not this job's identity, or unreadable:
    encode the clip from scratch.

    Fails closed: an identity that cannot be read off a file with a header reads
    as "not this job's", never as a reason to patch again.
    """
    if not _avci_is_already_patched(mxf_path):
        return "patch"
    return "reuse" if _avci_temp_uid_matches(mxf_path, uid_seed) else "rebuild"


def _avci_stamp_clip(mxf_path, uid_seed, attempts, log_fn):
    """Stamps one AVC-I stitch clip and reads the result back from the file.

    The patcher is called only while the clip reads as unstamped, and a failed
    patch leaves the file untouched, so a retry never stamps a clip twice.

    Returns:
        True once the clip carries this job's header; False when it still does
        not after `attempts` tries, or when it carries another job's header.
    """
    _name = os.path.basename(str(mxf_path))
    for _n in range(max(1, int(attempts))):
        _v = _avci_temp_reuse_verdict(mxf_path, uid_seed)
        if _v != "patch":
            return _v == "reuse"
        if _n:
            log_fn(f"[AVC-I] header stamp retry {_n}/{int(attempts) - 1} for {_name}")
            time.sleep(0.4)
        try:
            srv_avci_patch_mxf(mxf_path, log_fn=log_fn, uid_seed=uid_seed)
        except Exception as _pe:
            log_fn(f"[AVC-I] header stamp failed for {_name} ({_pe})")
    return _avci_temp_reuse_verdict(mxf_path, uid_seed) == "reuse"


# Every AVC-I output is written with this prefix ahead of the user's own prefix.
# It is stripped only when the header-byte scan confirms every frame carries the
# exact reference SEI1 bytes; that scan is an internal check, not a substitute
# for a playout-server test. Non-AVC-I outputs (XAVC, DVCPRO, MP4) are never
# stamped. This code never writes to any byte covered by _avci_stream_patch,
# _AVCI_SRV_SEI1 or any frozen constant.
_UNVERIFIED_PREFIX = "! ERROR - PLAYOUT SERVER TEST REQUIRED ! "


# Retry count for the stamp/strip renames; matches the note-rename helper so
# a brief hold by a preview grab or scanner does not leave a good file under
# its warning name.
_AVCI_GATE_RENAME_TRIES = 5


# A cancelled or crashed encode leaves the MXF unfinalised: the essence and
# header NALs are valid, but the closing Footer Partition and Random Index Pack
# were never written, so the container has no duration and no index. The
# header-byte gate (_avci_verify_header) and an ffmpeg decode both pass such a
# file. The ingest gateway rejects it, and a player shows a corrupt final frame
# (cut mid-slice).
#
# Detection is a pure byte scan of the file tail (no decode, no subprocess). A
# finalised OP1A MXF ends with a Footer Partition pack and normally a Random
# Index Pack; an interrupted write has neither.
_MXF_PARTITION_KEY = bytes((0x06, 0x0e, 0x2b, 0x34, 0x02, 0x05, 0x01, 0x01,
                            0x0d, 0x01, 0x02, 0x01, 0x01))

_MXF_FOOTER_KIND   = 0x04          # byte 13 of the partition key: 02=Header 03=Body 04=Footer

_MXF_RIP_KIND      = 0x11          # Random Index Pack

_GC_PREF12   = bytes.fromhex("060e2b34010201010d010301")   # generic container essence key, bytes 0..11

_GC_ITEM_PIC = 0x15          # essence key byte 12: picture item

_GC_ITEM_SND = 0x16          # essence key byte 12: sound item

_AVCI_WALK_CHUNK    = 16 << 20   # forward read size for the structural walk

_AVCI_WALK_SPAN_CAP = 500000     # constant-stride runs of metadata spans recorded for range re-checks


class _AvciWalkResult(object):
    """Verdict of one structural walk over a finished or growing AVC-I MXF.

    Attributes:
        ok: True when no structural failure was recorded.
        frame_count: Number of System Metadata Packs seen.
        first_sys: Offset of the first System Metadata Pack, or None.
        stride: Distance between the first two System Metadata Packs.
        stride_constant: True when every later distance matched `stride`.
        sys_offsets: None when the stride is constant (derive from first_sys +
            k * stride); otherwise the recorded offsets, capped.
        low_water: Offset of the first picture element; everything below it
            belongs to the muxer's header partition.
        has_footer: True when a Footer Partition pack was seen.
        has_rip: True when a Random Index Pack was seen.
        detail: Human-readable summary or first-failure description.
        last_pic: Offset of the last picture element, or None.
        expected_hdr: The header block every picture element was compared
            against (per-file padding window included), or None.
        follow: True when the walk was taken while the muxer wrote the file
            (_AvciFollowWalk).
        chain_mtime: For a follow walk, the file's mtime after the last
            in-place write recorded since the walk (_avci_follow_note_write).
        chain_ok: For a follow walk, False once a write was seen that the
            chain cannot account for.
    """

    __slots__ = ("path", "ok", "frame_count", "pictures", "sounds", "fills",
                 "partitions", "first_sys", "last_sys", "stride",
                 "stride_constant", "sys_offsets", "low_water", "has_footer",
                 "has_rip", "detail", "failure", "failures", "bytes_read",
                 "elapsed", "cpu", "file_size", "mtime", "spans", "spans_complete",
                 "complete", "last_pic", "expected_hdr", "follow", "chain_mtime",
                 "chain_ok")

    def __init__(self, path):
        self.path = path
        self.ok = False
        self.frame_count = 0
        self.pictures = 0
        self.sounds = 0
        self.fills = 0
        self.partitions = 0
        self.first_sys = None
        self.last_sys = None
        self.stride = None
        self.stride_constant = True
        self.sys_offsets = None
        self.low_water = None
        self.has_footer = False
        self.has_rip = False
        self.detail = ""
        self.failure = None
        self.failures = 0
        self.bytes_read = 0
        self.elapsed = 0.0
        self.cpu = 0.0
        self.file_size = 0
        self.mtime = None
        self.spans = None
        self.spans_complete = True
        self.complete = False
        self.last_pic = None
        self.expected_hdr = None
        self.follow = False
        self.chain_mtime = None
        self.chain_ok = False

    def size_matches(self, path):
        """True if `path` is the walked file at its walked length.

        Used after a length-preserving in-place write; the write's own byte
        ranges are re-read separately.
        """
        import os as _os
        try:
            if _os.path.abspath(path) != _os.path.abspath(self.path):
                return False
            return _os.path.getsize(path) == self.file_size
        except Exception:
            return False

    def matches(self, path):
        """True if this result was taken from `path` in its current state.

        Keyed on path, size and mtime, so a result is never reused across a
        write.
        """
        import os as _os
        try:
            if _os.path.abspath(path) != _os.path.abspath(self.path):
                return False
            st = _os.stat(path)
            return (st.st_size == self.file_size and st.st_mtime_ns == self.mtime)
        except Exception:
            return False

    def stamp(self):
        import os as _os
        try:
            st = _os.stat(self.path)
            self.file_size = st.st_size
            self.mtime = st.st_mtime_ns
        except Exception:
            self.file_size = 0
            self.mtime = None


class _AvciKlvStream(object):
    """Forward-only buffered reader for the structural walk.

    Never seeks backwards and never assumes a stride. The caller passes `limit`
    on every call so a growing file can be followed safely.
    """

    def __init__(self, path, chunk=_AVCI_WALK_CHUNK, fh=None):
        import os as _os
        self._own = fh is None
        self.f = open(path, "rb", buffering=0) if fh is None else fh
        self.chunk = int(chunk)
        self.buf = b""
        self.bpos = 0
        self.base = 0
        self.bytes_read = 0
        self.eof = False
        try:
            self.size = _os.path.getsize(path)
        except Exception:
            self.size = 0

    def close(self):
        if self._own:
            try:
                self.f.close()
            except Exception:
                pass

    @property
    def pos(self):
        return self.base + self.bpos

    def _fill(self, need):
        if len(self.buf) - self.bpos >= need:
            return True
        if self.bpos:
            self.buf = self.buf[self.bpos:]
            self.base += self.bpos
            self.bpos = 0
        while len(self.buf) < need:
            d = self.f.read(max(self.chunk, need - len(self.buf)))
            if not d:
                self.eof = True
                return False
            self.bytes_read += len(d)
            self.buf += d
        return True

    def peek(self, n):
        self._fill(n)
        return self.buf[self.bpos:self.bpos + n]

    def advance(self, n):
        have = len(self.buf) - self.bpos
        if n <= have:
            self.bpos += n
            return True
        n -= have
        self.buf = b""
        self.base = self.base + self.bpos + have
        self.bpos = 0
        while n > 0:
            d = self.f.read(min(self.chunk, n))
            if not d:
                self.eof = True
                return False
            self.bytes_read += len(d)
            n -= len(d)
            self.base += len(d)
        return True


def _avci_read_ber(head):
    """Returns (length, length_field_size) of the BER length field at head."""
    if not head:
        return None, 0
    x = head[0]
    if x < 0x80:
        return x, 1
    n = x & 0x7f
    if n == 0 or n > 8 or len(head) < 1 + n:
        return None, 0
    return int.from_bytes(head[1:1 + n], "big"), 1 + n


def _avci_starts_slice(blob):
    """Returns (is_coded_slice, nal_type) for the NAL start code at blob start."""
    if len(blob) >= 5 and blob[0] == 0 and blob[1] == 0 and blob[2] == 0 and blob[3] == 1:
        t = blob[4] & 0x1f
        return (t in (1, 5)), t
    if len(blob) >= 4 and blob[:3] == _AVCI_SC:
        t = blob[3] & 0x1f
        return (t in (1, 5)), t
    return False, -1


def _avci_recheck_ranges(path, writes, walk_result, log_fn=None):
    """Re-reads every byte range an injector wrote, checking content and location.

    Each range must read back byte-identical and lie either inside the muxer's
    header partition (below the walk's low_water) or inside the System Metadata
    Pack / Package Metadata / KLVFill run that precedes a picture element. A
    range that reaches into a picture element fails.

    Args:
        writes: [(offset, length, bytes_written)] as returned by
            _avci_inject_cutpoints / _avci_zero_material_tc with
            return_writes=True.

    Returns:
        (ok: bool, msg: str). Fails closed on anything unexpected.
    """
    def _log(m):
        if log_fn:
            try:
                log_fn(m)
            except Exception:
                pass

    if walk_result is None or not getattr(walk_result, "ok", False):
        return False, "no clean structural walk to check the injector ranges against"
    # Ranges inside the header partition (below low_water) need no spans;
    # a range past it is looked up in the recorded runs. Each run is four
    # values: first System Metadata Pack offset, stride, metadata length
    # (pack to picture element), frame count. A run list that was cut short
    # still answers for every frame it holds; a range past it fails closed.
    spans = getattr(walk_result, "spans", None)
    spans_complete = bool(getattr(walk_result, "spans_complete", False))
    low_water = walk_result.low_water or 0
    n_runs = len(spans) // 4 if spans is not None else 0

    def _in_metadata(off, ln):
        if ln <= 0:
            return False
        end = off + ln
        if end <= low_water:
            return True
        if spans is None:
            return False
        lo, hi = 0, n_runs - 1
        while lo <= hi:
            mid = (lo + hi) // 2
            first = spans[4 * mid]
            stride = spans[4 * mid + 1]
            meta_len = spans[4 * mid + 2]
            count = spans[4 * mid + 3]
            if off < first:
                hi = mid - 1
                continue
            k = (off - first) // stride if count > 1 else 0
            if k >= count:
                lo = mid + 1
                continue
            s = first + k * stride
            e = s + meta_len
            if off >= e:
                if k == count - 1:
                    lo = mid + 1
                    continue
                return False
            return end <= e
        return False

    checked = 0
    try:
        with open(path, "rb") as fh:
            for _w in writes or ():
                off = int(_w[0])
                data = bytes(_w[2]) if len(_w) > 2 else b""
                ln = int(_w[1]) if len(_w) > 1 else len(data)
                if not data or len(data) != ln:
                    return False, ("injector range at %d reported %d bytes but "
                                   "carried %d" % (off, ln, len(data)))
                if not _in_metadata(off, ln):
                    if spans is None or not spans_complete:
                        return False, ("injector range [%d, %d) lies past the header "
                                       "partition and metadata spans were not recorded "
                                       "in full for this file" % (off, off + ln))
                    return False, ("injector range [%d, %d) does not lie inside a "
                                   "metadata element" % (off, off + ln))
                fh.seek(off)
                got = fh.read(ln)
                if got != data:
                    _d = next((i for i in range(min(len(got), ln))
                               if got[i] != data[i]), -1)
                    return False, ("injector range at %d reads back wrong at byte %d"
                                   % (off, _d))
                checked += 1
    except Exception as exc:
        return False, "injector range re-check failed (%s)" % (exc,)
    _log("[Header verify] injector ranges re-checked: %d range(s) clean" % checked)
    return True, "%d injector range(s) verified" % checked


_AVCI_WALK_CACHE = []          # recent _AvciWalkResult objects, newest last

_AVCI_WALK_CACHE_MAX = 4

_AVCI_CACHE_LOCK = threading.Lock()   # guards _AVCI_WALK_CACHE and _AVCI_INJECT_WRITES across concurrent encodes


def _avci_walk_cache_get(path):
    """The cached walk for `path` in its CURRENT state, or None."""
    with _AVCI_CACHE_LOCK:
        for _i in range(len(_AVCI_WALK_CACHE) - 1, -1, -1):
            _r = _AVCI_WALK_CACHE[_i]
            try:
                if _r.matches(path):
                    return _r
            except Exception:
                continue
    return None


_AVCI_INJECT_WRITES = []        # (abspath, [(offset, length, bytes_written), ...])

_AVCI_INJECT_WRITES_MAX = 4


def _avci_injector_note(path, writes):
    """Records the byte ranges an injector wrote to `path`.

    Lets the delivery gate re-read exactly those ranges instead of re-scanning
    the whole file.
    """
    if not writes:
        return
    try:
        _p = os.path.abspath(path)
    except Exception:
        return
    with _AVCI_CACHE_LOCK:
        for _i in range(len(_AVCI_INJECT_WRITES) - 1, -1, -1):
            if _AVCI_INJECT_WRITES[_i][0] == _p:
                _AVCI_INJECT_WRITES[_i] = (_p, _AVCI_INJECT_WRITES[_i][1] + list(writes))
                return
        _AVCI_INJECT_WRITES.append((_p, list(writes)))
        while len(_AVCI_INJECT_WRITES) > _AVCI_INJECT_WRITES_MAX:
            _AVCI_INJECT_WRITES.pop(0)


def _avci_injector_writes_for(path):
    try:
        _p = os.path.abspath(path)
    except Exception:
        return []
    with _AVCI_CACHE_LOCK:
        for _e in reversed(_AVCI_INJECT_WRITES):
            if _e[0] == _p:
                return _e[1]
    return []


def _avci_walk_for_ranges(path):
    """Returns the structural walk last taken of `path`, for the range re-check.

    Matched on path alone: the walk is taken before the injector writes, so its
    size/mtime stamp no longer matches once they land. The caller re-confirms
    the size itself. Returns None when there is no walk, which makes the caller
    skip the range re-check rather than weaken it.
    """
    with _AVCI_CACHE_LOCK:
        for _r in reversed(_AVCI_WALK_CACHE):
            try:
                if os.path.abspath(_r.path) == os.path.abspath(path) and _r.ok:
                    return _r
            except Exception:
                continue
    return None


def _avci_walk_frames(mxf_path, log_fn=None) -> int:
    """Returns the frame count for a finished AVC-I MXF.

    Reuses the count from the delivery gate's structural walk of this exact
    file and falls back to _avci_count_frames, so a file is never walked twice
    for a number already in hand.
    """
    _r = _avci_walk_cache_get(mxf_path)
    if _r is not None and _r.ok and _r.frame_count > 0:
        return _r.frame_count
    return _avci_count_frames(mxf_path, log_fn=log_fn)


def _avci_walk_to_verdict(res, log_fn=None):
    """Converts an _AvciWalkResult to _avci_verify_header's 4-tuple contract."""
    if res.ok:
        msg = "PASS — %d frame(s) verified (structural walk)" % res.frame_count
        if log_fn:
            try:
                log_fn("[Header verify] %s" % msg)
            except Exception:
                pass
        return True, 0, res.frame_count, msg
    _f = res.failure or {}
    msg = ("FAIL — %s: %s" % (_f.get("check", "walk"),
                              _f.get("detail", res.detail or "structural walk failed")))
    if log_fn:
        try:
            log_fn("[Header verify] %s" % msg)
        except Exception:
            pass
    return False, max(1, res.failures), res.frame_count, msg


def _avci_stamped_name(path: str) -> str:
    """Returns the stamped variant of path without touching disk.

    Idempotent. Use it instead of _avci_stamp_unverified when the target does
    not exist yet, so ffmpeg never writes a clean name.
    """
    import os as _os
    dirp = _os.path.dirname(path)
    base = _os.path.basename(path)
    if base.startswith(_UNVERIFIED_PREFIX):
        return path
    return _os.path.join(dirp, _UNVERIFIED_PREFIX + base)


def _avci_warning_delivery_path(clean_final: str, stamped_path: str) -> str:
    """Returns where a file that failed its check is delivered, without touching disk.

    The destination folder of clean_final with the file name stamped_path
    carries, so the warning name travels with the file to the output folder.
    A file that passed its header check but could not be renamed (a reader
    held it) is delivered under clean_final: the delivery copy needs no
    rename of the source.
    """
    import os as _os
    if _avci_passed_but_stamped(stamped_path):
        return clean_final
    return _os.path.join(_os.path.dirname(clean_final), _os.path.basename(stamped_path))


_AVCI_PASSED_STAMPED = set()


def _avci_passed_key(path: str) -> str:
    import os as _os
    return _os.path.normcase(_os.path.abspath(path))


def _avci_passed_but_stamped(path: str) -> bool:
    """True if path passed the header check and only its rename back failed."""
    try:
        with _AVCI_CACHE_LOCK:
            return _avci_passed_key(path) in _AVCI_PASSED_STAMPED
    except Exception:
        return False


def _avci_stream_patch(read_fn, write_fn, chunk=1 << 20, header=None):
    """Streams the AVC-I patch from Annex-B input to patched output.

    Buffers at most one access unit, so memory use does not grow with file
    length. Keeps only the picture slices and rewrites each access unit's
    header.
    """
    _hdr = header if header is not None else _AVCI_PATCH_HEADER
    buf = bytearray()
    begin = -1
    eof = False
    au = []
    has_slice = [False]
    aud_mode = [None]

    def _nt(b):
        k = 3 if b[:3] == _AVCI_SC else 4
        return (b[k] & 0x1F) if len(b) > k else -1

    def _flush():
        if au:
            if has_slice[0]:
                write_fn(_hdr +
                         b"".join(x for x in au if _nt(x) in (1, 5)))
            elif not all(_nt(x) in (6, 7, 8, 9) for x in au):
                write_fn(b"".join(au))
        au.clear()
        has_slice[0] = False

    def _add(b):
        nt = _nt(b)
        if aud_mode[0] is None:
            aud_mode[0] = (nt == 9)
        boundary = (nt == 9) if aud_mode[0] else (nt == 7)
        if boundary and au:
            _flush()
        au.append(b)
        if nt in (1, 5):
            has_slice[0] = True

    def _core(idx):
        return idx if buf[idx:idx + 3] == _AVCI_SC else idx + 1

    while True:
        if not eof:
            d = read_fn(chunk)
            if d:
                buf += d
            else:
                eof = True
        if begin == -1:
            f = buf.find(_AVCI_SC)
            if f == -1:
                if eof:
                    break
                continue
            begin = f - 1 if (f >= 1 and buf[f - 1] == 0) else f
        while True:
            nxt = buf.find(_AVCI_SC, _core(begin) + 3)
            if nxt == -1:
                break
            end = nxt - 1 if buf[nxt - 1] == 0 else nxt
            _add(bytes(buf[begin:end]))
            begin = end
        if begin > 0:
            del buf[:begin]
            begin = 0
        if eof:
            break
    if begin != -1 and begin < len(buf):
        _add(bytes(buf[begin:]))
    _flush()


def _avci_nut_rewrap_split(mux_cmd):
    """Splits a mux command into a video-only rewrap hop plus a NUT-reading mux.

    The raw Annex-B h264 input is rewrapped to NUT first: a raw stream has no
    timestamps, so the muxer cannot interleave and holds the whole video in
    memory until end of stream; with container timestamps memory stays flat. The
    stream-patch stage is unaffected.

    Returns:
        (rewrap_cmd, new_mux_cmd), or (None, None) when the expected video-input pattern is absent; the caller keeps the original two-process topology.
    """
    try:
        i = mux_cmd.index("pipe:0")
    except ValueError:
        return None, None
    if not (i >= 5 and mux_cmd[i - 1] == "-i" and mux_cmd[i - 2] == "h264"
            and mux_cmd[i - 3] == "-f" and mux_cmd[i - 5] == "-r"):
        return None, None
    rate = mux_cmd[i - 4]
    new_mux = list(mux_cmd[:i - 5]) + ["-f", "nut", "-i", "pipe:0"] + list(mux_cmd[i + 1:])
    # ffmpeg 8+ infers 50 fps from the NUT packet duration; the explicit output rate keeps the 25 fps edit rate.
    _out_f = len(new_mux) - 1 - new_mux[::-1].index("-f")
    new_mux[_out_f:_out_f] = ["-r", rate]
    rewrap = [str(FFMPEG_EXE), "-hide_banner", "-loglevel", "error",
              "-r", rate, "-f", "h264", "-i", "pipe:0",
              "-c", "copy", "-bsf:v", "setts=pts=N*DURATION:dts=N*DURATION",
              "-f", "nut", "pipe:1"]
    return rewrap, new_mux


def _avci_stamp_unverified(path: str, log_fn=None) -> str:
    """Renames a file to prepend _UNVERIFIED_PREFIX to its filename.

    Written to disk immediately, not held in memory. Idempotent: if the
    prefix is already present, nothing changes. Retries over a few
    seconds (the same helper used for the post-delivery note renames)
    so a brief hold by a preview grab or a scanner does not lose the
    rename.

    Returns:
        The new path on success, or the original if the rename fails.
    """
    import os as _os
    dirp = _os.path.dirname(path)
    base = _os.path.basename(path)
    if base.startswith(_UNVERIFIED_PREFIX):
        return path
    stamped = _os.path.join(dirp, _UNVERIFIED_PREFIX + base)
    # A stamped path that crosses the Windows MAX_PATH limit (260 chars)
    # can make every downstream file op (open, rename, ffmpeg write) fail
    # silently or with a cryptic WinError. This is a loud warning only;
    # the rename below still fails closed via the except branch if the OS
    # refuses it.
    if len(stamped) >= 260:
        try:
            print(f"[AVC-I] WARNING: stamped path is {len(stamped)} chars "
                  f"(Windows MAX_PATH=260) -- the born-guilty prefix may push "
                  f"this over the limit and cause silent I/O failures: "
                  f"{stamped}", file=sys.stderr)
        except Exception:
            pass
    try:
        _err = _rename_output_retry(path, stamped, _AVCI_GATE_RENAME_TRIES)
        if not _err:
            # A walk taken under the clean name (the as-written check) stays
            # valid; only the name changed.
            try:
                _avci_walk_cache_rename(path, stamped)
            except Exception:
                pass
            return stamped
        raise OSError(_err)
    except Exception as _stamp_e:
        # A failed stamp rename breaks the born-guilty invariant: the file
        # stays under its clean name, unverified, and nothing downstream
        # knows to distrust it. This must be loud.
        _msg = (f"[AVC-I] failed to stamp '{_os.path.basename(path)}' as unverified "
                f"({_stamp_e}) after {_AVCI_GATE_RENAME_TRIES} tries -- born-guilty "
                f"invariant broken, file remains under its CLEAN name WITHOUT header "
                f"verification. Investigate immediately.")
        if log_fn:
            try:
                log_fn(_msg)
            except Exception:
                pass
        try:
            print(_msg, file=sys.stderr)
        except Exception:
            pass
        return path


def _avci_strip_unverified_prefix(stamped_path: str, clean_path: str, log_fn=None) -> bool:
    """Renames stamped_path (with _UNVERIFIED_PREFIX) to clean_path.

    Anchored match: only strips if the filename starts with the prefix.
    Retries over a few seconds (the same helper used for the
    post-delivery note renames) so a brief hold by a preview grab or a
    scanner does not leave a good, header-verified file under its
    warning-prefixed name.

    Returns:
        True on success, False on failure.
    """
    import os as _os
    base = _os.path.basename(stamped_path)
    if not base.startswith(_UNVERIFIED_PREFIX):
        return stamped_path == clean_path or _os.path.exists(clean_path)
    _err = _rename_output_retry(stamped_path, clean_path, _AVCI_GATE_RENAME_TRIES)
    if _err:
        if log_fn:
            try:
                log_fn("[Header verify] header PASSED but the rename back to the clean "
                       "name failed after %d tries (%s) -- the file is still good, it is "
                       "just sitting under its warning name '%s'; rename it by hand." % (
                       _AVCI_GATE_RENAME_TRIES, _err, base))
            except Exception:
                pass
        try:
            with _AVCI_CACHE_LOCK:
                if len(_AVCI_PASSED_STAMPED) > 256:
                    _AVCI_PASSED_STAMPED.clear()
                _AVCI_PASSED_STAMPED.add(_avci_passed_key(stamped_path))
        except Exception:
            pass
        return False
    # The walk the gate just took is still valid; only its name
    # changed.
    try:
        _avci_walk_cache_rename(stamped_path, clean_path)
    except Exception:
        pass
    return True


def _avci_walk_cache_put(res):
    """Caches one structural walk for reuse of its frame count and spans.

    Keyed on path, size and mtime, so a result is never reused across a
    write to that file. A fresh walk means a new file under that name,
    so byte ranges recorded for an earlier file there are dropped.
    """
    if res is None or not getattr(res, "complete", False):
        return
    try:
        _p = os.path.abspath(res.path)
    except Exception:
        return
    with _AVCI_CACHE_LOCK:
        for _i in range(len(_AVCI_WALK_CACHE) - 1, -1, -1):
            try:
                if os.path.abspath(_AVCI_WALK_CACHE[_i].path) == _p:
                    _AVCI_WALK_CACHE.pop(_i)
            except Exception:
                _AVCI_WALK_CACHE.pop(_i)
        _avci_injector_forget(_p)
        _AVCI_WALK_CACHE.append(res)
        while len(_AVCI_WALK_CACHE) > _AVCI_WALK_CACHE_MAX:
            _AVCI_WALK_CACHE.pop(0)


def _avci_walk_cache_rename(old_path, new_path):
    """Re-points a cached walk at the name its file now has.

    The delivery gate walks the stamped path and a rename strips the prefix
    straight after, so a cache keyed on path would stop matching: later lookups
    would re-read the file and the injector range re-check would pass unchecked.
    Only the path moves; the recorded size and mtime stay, so matches() still
    confirms the bytes are those that were walked.
    """
    import os as _os
    try:
        _old = _os.path.abspath(old_path)
        _new = _os.path.abspath(new_path)
    except Exception:
        return
    if _old == _new:
        return
    with _AVCI_CACHE_LOCK:
        # Drop any older entry already filed under the destination name.
        for _i in range(len(_AVCI_WALK_CACHE) - 1, -1, -1):
            try:
                if _os.path.abspath(_AVCI_WALK_CACHE[_i].path) == _new:
                    _AVCI_WALK_CACHE.pop(_i)
            except Exception:
                _AVCI_WALK_CACHE.pop(_i)
        # Ranges recorded under the destination name belong to the file that
        # had it before; ranges recorded under the old name move with the file.
        _avci_injector_forget(_new)
        for _i in range(len(_AVCI_INJECT_WRITES)):
            if _AVCI_INJECT_WRITES[_i][0] == _old:
                _AVCI_INJECT_WRITES[_i] = (_new, _AVCI_INJECT_WRITES[_i][1])
        for _r in _AVCI_WALK_CACHE:
            try:
                if _os.path.abspath(_r.path) == _old:
                    _r.path = _new
            except Exception:
                continue


def _avci_injector_forget(abs_path):
    """Drops the byte ranges recorded for `abs_path`.

    A new file now holds that name, so ranges an injector wrote into an
    earlier file there are never re-read against it. The caller holds
    _AVCI_CACHE_LOCK.
    """
    _AVCI_INJECT_WRITES[:] = [_e for _e in _AVCI_INJECT_WRITES if _e[0] != abs_path]


def _avci_count_frames(mxf_path, log_fn=None) -> int:
    """Counts the frames in a finished MXF without decoding.

    Walks the KLV structure and counts per-frame metadata packs. For
    constant-size AVC-I it binary-searches instead, falling back to a full
    walk on anything odd.

    Args:
        log_fn: Optional callable(str) routed to the operator-visible log;
            silent when None.
    """
    import time as _time_acf
    def _emit(msg):
        if log_fn is not None:
            try:
                log_fn(msg)
            except Exception:
                pass
    try:
        with open(str(mxf_path), "rb") as f:
            f.seek(0, 2); size = f.tell(); f.seek(0)
            # Fast path: the first two SYS packs give a fixed per-frame
            # stride, then binary-search the last frame (a SYS sits at
            # first + k*stride only while k < N). A third SYS pack confirms
            # the stride is constant; variable-size frames (XAVC, or any
            # non-intra/VBR essence) skip the stride search entirely.
            first = second = third = None
            pos = 0
            while pos < size:
                f.seek(pos); key = f.read(16)
                if len(key) < 16:
                    break
                L, lensz = _cp_read_ber(f)
                if L is None:
                    break
                if key == _CP_SYS_KEY:
                    if first is None:
                        first = pos
                    elif second is None:
                        second = pos
                    else:
                        third = pos
                        break
                pos = pos + 16 + lensz + L
            _const_stride = (first is not None and second is not None and second > first
                             and (third is None or third - second == second - first))
            if _const_stride:
                stride = second - first
                def _sys_at(k):
                    off = first + k * stride
                    if off + 16 > size:
                        return False
                    f.seek(off); return f.read(16) == _CP_SYS_KEY
                lo, hi = 1, (size - first) // stride + 2
                while lo < hi:
                    mid = (lo + hi + 1) // 2
                    if _sys_at(mid):
                        lo = mid
                    else:
                        hi = mid - 1
                n = lo + 1
                # Trust only if the last frame IS a SYS, the frame past it
                # is NOT, and a midpoint spot-check holds (guards against a
                # footer coincidentally matching the key at a stride multiple).
                if _sys_at(n - 1) and not _sys_at(n) and (n < 4 or _sys_at(n // 2)):
                    # Plausibility: the implied end of the last frame must
                    # account for most of the file. After a demux+remux the
                    # interleaving changes and the constant-stride assumption
                    # breaks, giving a far-too-small count. If implied_end is <
                    # 90% of the real file size, discard the fast-path answer
                    # and fall through to the full walk.
                    implied_end = first + n * stride
                    if implied_end >= size * 0.9:
                        return n
                    # Stride assumption is unsafe: notify the operator
                    # and fall through to the full walk.
                    _emit(
                        "[Frame count] constant-stride fast path REJECTED "
                        "(implied_end=%d < 90%% of file_size=%d, stride_n=%d) — "
                        "using full KLV walk instead." % (implied_end, size, n))
                    try:
                        import logging as _log_acf
                        _log_acf.getLogger(__name__).warning(
                            "[Frame count] _avci_count_frames: stride fast path rejected "
                            "(implied_end=%d < 90%% of file_size=%d, n=%d); "
                            "falling back to full KLV walk", implied_end, size, n)
                    except Exception:
                        pass
            # Fallback: full KLV walk counting metadata packs;
            # works for any structure.
            _emit(
                "[Frame count] %s — counting frames with a full KLV walk "
                "(may take several minutes on a large file)."
                % ("frame sizes vary (not constant-size intra)"
                   if (first is not None and second is not None and not _const_stride)
                   else "constant-stride fast path unavailable for this file"))
            f.seek(0); n = 0; pos = 0
            _hb_last = _time_acf.monotonic()
            while pos < size:
                f.seek(pos); key = f.read(16)
                if len(key) < 16:
                    break
                L, lensz = _cp_read_ber(f)
                if L is None:
                    break
                if key == _CP_SYS_KEY:
                    n += 1
                pos = pos + 16 + lensz + L
                _now = _time_acf.monotonic()
                if _now - _hb_last >= 5.0:
                    _hb_last = _now
                    _pct = (pos * 100 // size) if size else 0
                    _emit("[Frame count] full KLV walk — %d%% scanned (%d / %d bytes), %d frames so far" % (_pct, pos, size, n))
            return n
    except Exception:
        return 0


def _is_avci50_file(mxf_path: str) -> tuple:
    """Returns whether a file is genuine AVC-Intra 50 output.

    Only this format gets the header patch/verify machinery. Identified by the
    encoded picture, not the extension: h264 1440x1080 yuv420p10le, read in
    one ffprobe call. AVC-I 100 (1920x1080 yuv422p10le), XAVC (8-bit) and
    DVCPRO HD (dvvideo) are rejected.

    Fails closed: anything unidentifiable returns False, since wrongly treating
    a file as AVC-I 50 corrupts it while wrongly skipping one costs nothing.

    Returns:
        (is_avci50: bool, reason: str). reason is set only on False.
    """
    try:
        cf = subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0
        out = subprocess.run(
            [str(FFPROBE_EXE), "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=codec_name,width,height,pix_fmt", "-of",
             "default=noprint_wrappers=1", str(mxf_path)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            creationflags=cf, timeout=30).stdout
        f = dict(l.split("=", 1) for l in out.splitlines() if "=" in l)
        codec = (f.get("codec_name") or "").strip().lower()
        if codec != "h264":
            return False, f"video is {codec or chr(63)}, not AVC-Intra"
        width = (f.get("width") or "").strip()
        height = (f.get("height") or "").strip()
        pix = (f.get("pix_fmt") or "").strip()
        if (width, height) != ("1440", "1080"):
            return False, (f"{width}x{height} is not the 1440x1080 AVC-Intra 50 raster "
                           f"(AVC-Intra 100 is 1920x1080 and is never patched)")
        if pix != "yuv420p10le":
            return False, f"pixel format {pix} is not AVC-Intra 50 (expects yuv420p10le)"
        return True, ""
    except Exception as exc:
        return False, f"could not identify the video ({exc})"


class _AvciWalker(object):
    """Single structural walk over an AVC-I MXF.

    One forward read, no stride assumption, resettable at body partition packs.
    Per edit unit it requires, in order: System Metadata Pack, Package Metadata
    pack, optional KLVFill, the picture element, then only sound elements and
    KLVFill. The picture element's value must begin with the full
    _AVCI_PATCH_HEADER, with the per-file window _AVCI_UID_LO.._AVCI_UID_HI
    inside the SEI1 occurrence derived from the FIRST picture element, and the
    byte after that header must start a type 1 or 5 slice NAL.

    A unit whose picture element carries a doubled AUD+SPS+PPS preamble fails
    the header comparison; a unit with no coded slice fails check (c). There is
    no allowance for a slice-less access unit.

    Read-only: never writes, renames or decodes, and touches an AVC-I byte
    constant only to compare against it.
    """

    def __init__(self, path, stop_at_first=True, chunk=_AVCI_WALK_CHUNK, uid_starts=None,
                 fh=None):
        import array as _array
        import time as _time
        self.res = _AvciWalkResult(path)
        self.stop_at_first = bool(stop_at_first)
        # Frame indices where a joined clip starts; the per-file window is
        # re-derived there.
        self.uid_starts = frozenset(uid_starts) if uid_starts else None
        self.st = _AvciKlvStream(path, chunk, fh=fh)
        self.header = _AVCI_PATCH_HEADER
        self.hlen = len(self.header)
        self.need = self.hlen + 8
        try:
            _sei1_off = (2 * len(_AVCI_SRV_AUD) + len(_AVCI_SRV_SPS)
                         + len(_AVCI_SRV_PPS))
        except Exception:
            _sei1_off = None
        if _AVCI_UID_ENABLED and _sei1_off is not None:
            self.uid_lo = _sei1_off + _AVCI_UID_LO
            self.uid_hi = _sei1_off + _AVCI_UID_HI
        else:
            self.uid_lo = self.uid_hi = None
        self.expected = None
        self.state = "outside"
        self._spans = _array.array("q")
        self._spans_full = False
        self._sys_list = _array.array("q")
        self._pending_sys = -1
        self._t0 = _time.perf_counter()
        self._c0 = _time.process_time()
        self.stopped = False
        self.pending = None

    def _record_span(self, sys_off, pic_off):
        """Adds one frame's metadata span to the run list.

        A frame extends the last run when its pack follows at the run's stride
        and its metadata length matches; otherwise it opens a new run. Once the
        run list is full no later frame is recorded.
        """
        sp = self._spans
        meta_len = pic_off - sys_off
        n = len(sp)
        if self._spans_full:
            return
        if n:
            first, stride, last_len, count = sp[n - 4], sp[n - 3], sp[n - 2], sp[n - 1]
            if meta_len == last_len:
                last_sys = first + (count - 1) * stride
                if count == 1 and sys_off > last_sys:
                    sp[n - 3] = sys_off - last_sys
                    sp[n - 1] = 2
                    return
                if count > 1 and sys_off - last_sys == stride:
                    sp[n - 1] = count + 1
                    return
            if n >= 4 * _AVCI_WALK_SPAN_CAP:
                self._spans_full = True
                self.res.spans_complete = False
                return
        sp.append(sys_off)
        sp.append(0)
        sp.append(meta_len)
        sp.append(1)

    def _fail(self, kind, detail, frame, off):
        r = self.res
        r.failures += 1
        if r.failure is None:
            r.failure = {"check": kind, "detail": detail, "frame": frame,
                         "offset": off}
            r.detail = "%s at frame %s, offset %s: %s" % (kind, frame, off, detail)

    def run(self, limit=None):
        """Consumes every complete KLV item that ends at or below `limit`.

        Args:
            limit: Offset to stop at; defaults to the file size seen at open.

        Returns:
            True while the walk may continue, False once it has stopped.
        """
        if self.stopped:
            return False
        self.pending = None
        r = self.res
        st = self.st
        if limit is None:
            limit = st.size
        hlen = self.hlen
        need = self.need
        while st.pos < limit:
            here = st.pos
            if here + 25 > limit:
                head = st.peek(25)
                if len(head) < 17:
                    break
            else:
                head = st.peek(25)
            key = head[:16]
            if len(key) < 16:
                if key.strip(b"\x00"):
                    self._fail("klv", "trailing %d bytes at %d are not a KLV key"
                               % (len(key), here), r.frame_count, here)
                    self.stopped = True
                break
            L, lensz = _avci_read_ber(head[16:])
            if L is None:
                self._fail("klv", "unreadable BER length at %d (key %s)"
                           % (here, key.hex()), r.frame_count, here)
                self.stopped = True
                break
            item_end = here + 16 + lensz + L
            if item_end > limit:
                self.pending = (here, key.hex(), L, item_end)
                break

            if key == _CP_SYS_KEY:
                if self.state in ("after_sys", "after_pmd"):
                    self._fail("order", "system metadata pack at %d but the previous "
                               "edit unit had no picture element" % here,
                               r.frame_count, here)
                if r.last_sys is not None:
                    d = here - r.last_sys
                    if r.stride is None:
                        r.stride = d
                    elif d != r.stride:
                        r.stride_constant = False
                else:
                    r.first_sys = here
                r.last_sys = here
                r.frame_count += 1
                self._pending_sys = here
                if len(self._sys_list) < _AVCI_WALK_SPAN_CAP:
                    self._sys_list.append(here)
                self.state = "after_sys"

            elif key[:14] == _CP_PMD_PREF14:
                if self.state != "after_sys":
                    self._fail("order", "package metadata pack at %d outside an "
                               "edit unit" % here, r.frame_count, here)
                self.state = "after_pmd"

            elif key[:13] == _CP_FILL13:
                r.fills += 1

            elif key[:12] == _GC_PREF12 and len(key) > 12 and key[12] == _GC_ITEM_PIC:
                r.pictures += 1
                fno = r.frame_count - 1
                if r.low_water is None:
                    r.low_water = here
                r.last_pic = here
                if self.state not in ("after_sys", "after_pmd"):
                    self._fail("order", "picture element at %d is not the first "
                               "essence element of its edit unit (state=%s)"
                               % (here, self.state), fno, here)
                blob = st.peek(16 + lensz + need)[16 + lensz:]
                if len(blob) < need:
                    self._fail("truncated", "picture element at %d holds %d bytes, "
                               "fewer than one patch header plus slice start (%d)"
                               % (here, len(blob), need), fno, here)
                else:
                    cand = blob[:hlen]
                    if self.uid_starts is not None and fno in self.uid_starts:
                        self.expected = None
                    if self.expected is None:
                        if self.uid_lo is None or self.uid_hi >= hlen:
                            self.expected = self.header
                        else:
                            self.expected = (self.header[:self.uid_lo]
                                             + cand[self.uid_lo:self.uid_hi + 1]
                                             + self.header[self.uid_hi + 1:])
                    if cand != self.expected:
                        i = next((k for k in range(hlen)
                                  if cand[k] != self.expected[k]), -1)
                        self._fail("header", "patch header mismatch at header byte "
                                   "%d (file %02x, reference %02x), picture element "
                                   "at %d" % (i, cand[i], self.expected[i], here),
                                   fno, here)
                    else:
                        _sl, _t = _avci_starts_slice(blob[hlen:])
                        if not _sl:
                            self._fail("slice", "byte %d of the picture element is "
                                       "not a coded slice NAL (nal_type=%d, bytes %s)"
                                       % (hlen, _t, blob[hlen:hlen + 5].hex()),
                                       fno, here)
                if self._pending_sys >= 0:
                    self._record_span(self._pending_sys, here)
                self._pending_sys = -1
                self.state = "after_pic"

            elif key[:12] == _GC_PREF12 and len(key) > 12 and key[12] == _GC_ITEM_SND:
                r.sounds += 1
                if self.state != "after_pic":
                    self._fail("order", "sound element at %d precedes its unit's "
                               "picture element" % here, r.frame_count - 1, here)

            elif key[:13] == _MXF_PARTITION_KEY:
                r.partitions += 1
                if len(key) > 13 and key[13] == _MXF_FOOTER_KIND:
                    r.has_footer = True
                elif len(key) > 13 and key[13] == _MXF_RIP_KIND:
                    r.has_rip = True
                self.state = "outside"

            if r.failure is not None and self.stop_at_first:
                self.stopped = True
                return False
            if not st.advance(16 + lensz + L):
                self._fail("truncated", "element at %d declares %d bytes past the "
                           "end of the file" % (here, L), r.frame_count, here)
                self.stopped = True
                return False
        return not self.stopped

    def finish(self, require_footer=True, expect_frames=None):
        """Closes the walk and returns the verdict. Fails closed on any surprise."""
        import time as _time
        r = self.res
        if not self.stopped:
            if r.failure is None and self.pending is not None:
                _po, _pk, _pl, _pe = self.pending
                self._fail("truncated", "element at %d (key %s) declares %d bytes "
                           "ending at %d, past the end of the file"
                           % (_po, _pk, _pl, _pe), r.frame_count, _po)
            if r.failure is None and r.frame_count and r.pictures != r.frame_count:
                self._fail("count", "%d system metadata packs but %d picture elements"
                           % (r.frame_count, r.pictures), r.frame_count, -1)
            if r.failure is None and r.frame_count and r.sounds != 8 * r.frame_count:
                self._fail("count", "%d sound elements for %d frames (expected %d)"
                           % (r.sounds, r.frame_count, 8 * r.frame_count),
                           r.frame_count, -1)
            if r.failure is None and r.frame_count == 0:
                self._fail("count", "no system metadata packs found: not a "
                           "frame-wrapped MXF", 0, -1)
            if r.failure is None and require_footer and not r.has_footer:
                self._fail("container", "no footer partition: the file was never "
                           "closed, so it is truncated or still being written",
                           r.frame_count, -1)
            if (r.failure is None and expect_frames is not None
                    and int(expect_frames) != r.frame_count):
                self._fail("count", "%d frames walked but %d were expected"
                           % (r.frame_count, int(expect_frames)),
                           r.frame_count, -1)
        r.bytes_read = self.st.bytes_read
        r.elapsed = _time.perf_counter() - self._t0
        r.cpu = _time.process_time() - self._c0
        r.ok = (r.failure is None)
        r.complete = True
        if r.stride_constant and r.frame_count > 0:
            r.sys_offsets = None
        else:
            r.sys_offsets = self._sys_list
        r.spans = self._spans
        r.expected_hdr = self.expected
        if r.ok and not r.detail:
            r.detail = ("%d frames, %d picture, %d sound, %d partitions, "
                        "stride=%s constant=%s, footer=%s rip=%s"
                        % (r.frame_count, r.pictures, r.sounds, r.partitions,
                           r.stride, r.stride_constant, r.has_footer, r.has_rip))
        self.st.close()
        r.stamp()
        return r


def _avci_walk_verify(path, stop_at_first=True, size_limit=None,
                      require_footer=True, expect_frames=None, chunk=_AVCI_WALK_CHUNK,
                      uid_starts=None):
    """Walks a finished AVC-I MXF once; the delivery gate's check.

    Replaces the anchor search plus a separate frame count with a single
    forward read. Returns an _AvciWalkResult; structural damage is reported,
    never raised.

    Args:
        stop_at_first: Stop at the first failure (the gate wants a verdict,
            not a census).
        size_limit: Do not read past this offset.
        require_footer: A file with no footer partition was never closed and
            FAILS.
        expect_frames: When given, the walked count must equal it.
        uid_starts: Frame indices where a joined clip starts; only there may
            the per-file padding window take a new value. None = one value
            per file.
    """
    w = _AvciWalker(path, stop_at_first=stop_at_first, chunk=chunk, uid_starts=uid_starts)
    try:
        w.run(limit=size_limit)
    except Exception as exc:
        w._fail("walk", "structural walk raised %s" % (exc,), w.res.frame_count, -1)
    return w.finish(require_footer=require_footer,
                    expect_frames=expect_frames)


_AVCI_FOLLOW_LAG  = 4 << 20   # bytes kept between the follower and the end of the growing file

_AVCI_FOLLOW_POLL = 0.25      # seconds between follower reads

_AVCI_FOLLOW_ABANDON = 120.0  # seconds after the muxer exits before an un-ended follower closes itself


def _avci_mtime_ns(path):
    """The file's mtime in ns, or None when it cannot be read."""
    try:
        return os.stat(path).st_mtime_ns
    except Exception:
        return None


def _avci_follow_entry(path):
    """The newest cached walk of `path` when it is a follow walk, else None."""
    try:
        _p = os.path.abspath(path)
    except Exception:
        return None
    for _r in reversed(_AVCI_WALK_CACHE):
        try:
            if os.path.abspath(_r.path) == _p:
                return _r if getattr(_r, "follow", False) else None
        except Exception:
            continue
    return None


def _avci_follow_note_write(path, mtime_before):
    """Extends a follow walk's write chain past one recorded in-place writer.

    Called by each in-place writer after it has closed the file. The chain
    holds only when the file's mtime before the writer ran is the chain's
    current mtime and the size is unchanged; any other change to the file
    breaks it, and the gate then reads the whole file.
    """
    try:
        _st = os.stat(path)
    except Exception:
        _st = None
    with _AVCI_CACHE_LOCK:
        _r = _avci_follow_entry(path)
        if _r is None or not _r.chain_ok:
            return
        if (_st is None or mtime_before is None or mtime_before != _r.chain_mtime
                or _st.st_size != _r.file_size):
            _r.chain_ok = False
            return
        _r.chain_mtime = _st.st_mtime_ns


def _avci_pic_header_at(fh, off, expected):
    """Re-reads one picture element and compares its patch header.

    Returns:
        (ok: bool, detail: str).
    """
    hlen = len(expected)
    fh.seek(off)
    head = fh.read(16 + 9 + hlen + 8)
    key = head[:16]
    if len(key) < 16 or key[:12] != _GC_PREF12 or key[12] != _GC_ITEM_PIC:
        return False, "no picture element at %d" % off
    L, lensz = _avci_read_ber(head[16:])
    if L is None or L < hlen + 8:
        return False, "picture element at %d is shorter than its header" % off
    blob = head[16 + lensz:16 + lensz + hlen + 8]
    if len(blob) < hlen + 8:
        return False, "picture element at %d is truncated" % off
    if blob[:hlen] != expected:
        i = next((k for k in range(hlen) if blob[k] != expected[k]), -1)
        return False, "patch header mismatch at header byte %d, picture element at %d" % (i, off)
    if not _avci_starts_slice(blob[hlen:])[0]:
        return False, "picture element at %d has no coded slice after its header" % off
    return True, ""


def _avci_header_region_ok(path, res):
    """Re-walks the file from 0 up to the first picture element.

    The muxer rewrites its header partition when it closes the file, and
    header writers (material timecode) change it after that, so the follow
    walk's view of this region is re-read.

    Returns:
        (ok: bool, detail: str).
    """
    lw = res.low_water
    if not lw or res.first_sys is None:
        return False, "no first picture element recorded"
    w = _AvciWalker(path, stop_at_first=True)
    try:
        w.run(limit=lw)
        if w.res.failure is not None:
            return False, w.res.detail
        if w.st.pos != lw:
            return False, "the header region ends at %d, not at the first picture element (%d)" % (w.st.pos, lw)
        if w.res.frame_count != 1 or w.res.first_sys != res.first_sys:
            return False, "the first edit unit's metadata has moved"
        return True, ""
    finally:
        w.st.close()


class _AvciFollowWalk(object):
    """Runs the structural walk on an AVC-I MXF while the muxer writes it.

    The walk stays _AVCI_FOLLOW_LAG bytes behind the end of the growing file,
    so it reads what was just written (still in memory) instead of reading the
    finished file back. end(commit=True) after the muxer has exited walks the
    rest, re-walks the rewritten header region and caches the result for the
    delivery gate (_avci_follow_verify). Any problem leaves nothing cached, so
    the gate reads the whole file as before. Read-only.
    """

    def __init__(self, path, log_fn=None):
        self.path = str(path)
        self.log_fn = log_fn
        self.declined = None
        try:
            if os.path.exists(self.path):
                self.declined = "the output file was already on disk when the encode started"
        except Exception as exc:
            self.declined = "the output path could not be checked (%s)" % (exc,)
        self._stop = threading.Event()
        self._thread = None
        self._walker = None
        self._fh = None
        self._error = None
        self._ended = False
        self._writer_alive = None

    def _log(self, m):
        if self.log_fn:
            try:
                self.log_fn(m)
            except Exception:
                pass

    def start(self, writer_alive=None):
        """Starts the follower.

        Args:
            writer_alive: Callable returning False once the muxer has exited;
                the follower then closes its handle by itself if end() has
                not been called within _AVCI_FOLLOW_ABANDON seconds.
        """
        if self.declined is not None or self._thread is not None:
            return
        self._writer_alive = writer_alive
        self._thread = threading.Thread(target=self._loop, name="avci-follow-walk", daemon=True)
        self._thread.start()

    def _size(self):
        return os.fstat(self._fh.fileno()).st_size

    def _loop(self):
        import time as _time
        _dead_since = None
        try:
            while not self._stop.is_set():
                if self._walker is None and os.path.exists(self.path):
                    self._fh = open(self.path, "rb", buffering=0)
                    self._walker = _AvciWalker(self.path, stop_at_first=True, fh=self._fh)
                if self._walker is not None:
                    lim = self._size() - _AVCI_FOLLOW_LAG
                    if lim > self._walker.st.pos and not self._walker.run(limit=lim):
                        return
                _wa = self._writer_alive
                if _wa is not None and not _wa():
                    if _dead_since is None:
                        _dead_since = _time.monotonic()
                    elif _time.monotonic() - _dead_since > _AVCI_FOLLOW_ABANDON:
                        self._error = "abandoned after the muxer exited"
                        if self._fh is not None:
                            self._fh.close()
                        return
                self._stop.wait(_AVCI_FOLLOW_POLL)
        except Exception as exc:
            self._error = exc

    def end(self, commit):
        """Stops the follower; with commit=True finishes and caches the walk.

        Always closes the follower's handle, so a later rename or replace of
        the file is not blocked. Idempotent.
        """
        if self._ended:
            return
        self._ended = True
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=60.0)
        try:
            if not commit:
                return
            why = None
            if self.declined is not None:
                why = self.declined
            elif self._thread is None:
                why = "the follower did not start"
            elif self._thread.is_alive():
                why = "the follower did not stop in time"
            elif self._error is not None:
                why = "the follower stopped on an error (%s)" % (self._error,)
            elif self._walker is None:
                if os.path.exists(self.path):
                    self._fh = open(self.path, "rb", buffering=0)
                    self._walker = _AvciWalker(self.path, stop_at_first=True, fh=self._fh)
                else:
                    why = "the output file never appeared"
            if why is None:
                w = self._walker
                w.run(limit=self._size())
                res = w.finish(require_footer=True)
                if not res.ok:
                    why = "it found a problem (%s)" % (res.detail,)
                else:
                    _hok, _hwhy = _avci_header_region_ok(self.path, res)
                    if not _hok:
                        why = "the header region did not re-read cleanly (%s)" % (_hwhy,)
            if why is not None:
                self._log("[Header verify] no as-written check for '%s': %s - the "
                          "delivery check reads the whole file"
                          % (os.path.basename(self.path), why))
                return
            res.follow = True
            res.chain_ok = True
            res.chain_mtime = res.mtime
            _avci_walk_cache_put(res)
            self._log("[Header verify] checked as written: %d frame(s), %.0f MB read "
                      "while the file was written" % (res.frame_count, res.bytes_read / 1048576.0))
        except Exception as exc:
            self._log("[Header verify] as-written check ended with an error (%s) - the "
                      "delivery check reads the whole file" % (exc,))
        finally:
            try:
                if self._fh is not None:
                    self._fh.close()
            except Exception:
                pass


def _avci_follow_verify(mxf_path, log_fn=None):
    """The delivery gate's check for a file walked while it was written.

    Uses the cached follow walk when nothing has changed the file since except
    in-place writers that recorded their writes. Re-reads only: the header
    region, the first and last picture elements, and every recorded write.

    Returns:
        _avci_verify_header's 4-tuple on PASS, or None when the whole file must
        be read instead (reason logged).
    """
    def _log(m):
        if log_fn:
            try:
                log_fn(m)
            except Exception:
                pass

    with _AVCI_CACHE_LOCK:
        res = _avci_follow_entry(mxf_path)
    if res is None:
        return None

    def _full(why):
        _log("[Header verify] as-written result not used (%s) - reading the whole file" % why)
        return None

    try:
        if not res.ok or not res.complete:
            return _full("the walk did not pass")
        if not res.chain_ok:
            return _full("the file was changed by a step that did not record its writes")
        st = os.stat(mxf_path)
        if st.st_size != res.file_size:
            return _full("the file size changed since it was written")
        if st.st_mtime_ns != res.chain_mtime:
            return _full("the file was changed after its last recorded write")
        if res.expected_hdr is None or res.last_pic is None:
            return _full("no picture header recorded")
        _ok, _why = _avci_header_region_ok(mxf_path, res)
        if not _ok:
            return _full("header region: %s" % _why)
        with open(mxf_path, "rb") as fh:
            for _off in (res.low_water, res.last_pic):
                _ok, _why = _avci_pic_header_at(fh, _off, res.expected_hdr)
                if not _ok:
                    return _full(_why)
        _writes = _avci_injector_writes_for(mxf_path)
        if _writes:
            _ok, _why = _avci_recheck_ranges(mxf_path, _writes, res, log_fn=log_fn)
            if not _ok:
                return _full(_why)
        if os.stat(mxf_path).st_mtime_ns != res.chain_mtime:
            return _full("the file changed during the check")
        with _AVCI_CACHE_LOCK:
            res.stamp()
            res.chain_mtime = res.mtime
    except Exception as exc:
        return _full("error: %s" % (exc,))
    msg = ("PASS — %d frame(s) verified as written; re-read the header region, the "
           "first and last frames and %d recorded write(s)"
           % (res.frame_count, len(_writes)))
    _log("[Header verify] %s" % msg)
    return True, 0, res.frame_count, msg


def _avci_verify_header(mxf_path: str, log_fn=None, full_scan: bool = False,
                        uid_starts=None) -> tuple:
    """Verifies the header bytes of an AVC-I MXF.

    Strict allowlist: bytes must be identical to the reference or the file
    FAILS. No heuristics, no known-bad-pattern matching.

    full_scan=True (delivery-gate default): a file walked while it was written
    (_AvciFollowWalk) and changed since only by recorded in-place writes is
    passed by _avci_follow_verify without reading it again; otherwise one
    structural walk of the whole container, _avci_walk_verify. Per frame it checks the entire
    _AVCI_PATCH_HEADER (not the SEI1 occurrence alone), that a coded slice NAL
    follows it, the element order inside each edit unit, the picture and sound
    element counts, and finally the presence of a footer partition (no footer =
    never closed = FAILS). It also returns the frame count, so no caller needs a
    second pass.

    full_scan=False (SEI1 occurrence of the first and last frame only): operator
    override only. Inadequate: a single-byte fault in a middle frame was wrongly
    PASSED.

    Offsets _AVCI_UID_LO.._AVCI_UID_HI (83-114) are unused padding that may
    carry a per-file value (see _avci_make_padding_uid). Neither mode
    hard-compares that window against the static reference: both take the file's
    expected value from the FIRST occurrence found, then require every other
    occurrence (including the frozen 38-82 identity window and the 115+ tail) to
    match that same per-file block exactly. A file with no per-file value
    (padding still 0xFF) is unaffected.

    Args:
        uid_starts: full_scan only. Frame indices where a joined clip starts, for
            a straight-copy join of separately stamped clips; the padding window
            may take a new value at those frames only. Every other header byte is
            still compared.

    Returns:
        (pass: bool, fail_count: int, total_count: int, message: str). On any
        exception or unreadable file: (False, -1, 0, error_message).

    Fails closed: if verification cannot run for any reason, the file FAILS.
    Never decodes video; no ffmpeg; read-only.
    """
    import mmap as _mmap
    import os as _os
    try:
        fsize = _os.path.getsize(mxf_path)
        if fsize == 0:
            return False, 0, 0, "file is empty"

        if full_scan:
            if uid_starts is None:
                _fv = _avci_follow_verify(mxf_path, log_fn=log_fn)
                if _fv is not None:
                    return _fv
            _wres = _avci_walk_verify(mxf_path, stop_at_first=True, uid_starts=uid_starts)
            _avci_walk_cache_put(_wres)
            return _avci_walk_to_verdict(_wres, log_fn=log_fn)

        # The first 20 bytes of SEI1 are the search anchor: start_code(4) +
        # nal_type(1=SEI) + sei_message_type(1=05, user_data_unreg) +
        # payload length prefix (ff,ff) + first bytes of the UUID.
        # The UUID (SEI1 bytes 8-23) is f7493eb3d40047968686c9707b64372a,
        # specific to the playout-server format. Native ffmpeg AVC-I output
        # uses the same NAL/SEI type bytes but a different UUID and
        # payload, so it matches the anchor but fails the full 506-byte
        # equality check.
        _anchor = _AVCI_SRV_SEI1[:20]
        _ref = _AVCI_SRV_SEI1
        _ref_len = len(_ref)

        with open(mxf_path, "rb") as _f:
            mm = _mmap.mmap(_f.fileno(), 0, access=_mmap.ACCESS_READ)
            try:
                p1 = mm.find(_anchor, 0)
                if p1 < 0:
                    return (False, 0, 0,
                            "FAIL — no SEI1 anchor in first frame region: file may "
                            "not be patched AVC-I or may be truncated")
                _first_candidate = mm[p1:p1 + _ref_len]
                # Expected block = static reference, with the padding
                # window (83-114) taken from this file's own first
                # occurrence (see docstring).
                if len(_first_candidate) == _ref_len:
                    _expected = (_ref[:_AVCI_UID_LO] +
                                 _first_candidate[_AVCI_UID_LO:_AVCI_UID_HI + 1] +
                                 _ref[_AVCI_UID_HI + 1:])
                else:
                    _expected = _ref
                first_ok = (_first_candidate == _expected)
                # Last frame: scan the last 2 MB for the last occurrence.
                _search_back = max(0, mm.size() - 2 * 1024 * 1024)
                last_p = -1
                sp = _search_back
                while True:
                    p = mm.find(_anchor, sp)
                    if p < 0:
                        break
                    last_p = p
                    sp = p + 1
                if last_p < 0:
                    return (False, 0, 0,
                            "FAIL — no SEI1 anchor in last-frame region: "
                            "file may be truncated or incomplete")
                last_ok = (mm[last_p:last_p + _ref_len] == _expected)
                total_count = 2
                fail_count = (0 if first_ok else 1) + (0 if last_ok else 1)
                if fail_count == 0:
                    msg = "PASS — first+last frame headers verified"
                    if log_fn:
                        try:
                            log_fn(f"[Header verify] {msg}")
                        except Exception:
                            pass
                    return True, 0, total_count, msg
                # Report the first differing byte for diagnosis.
                _bad = mm[p1:p1 + _ref_len] if not first_ok else mm[last_p:last_p + _ref_len]
                _diff_at = next(
                    (i for i, (a, b) in enumerate(zip(_expected, _bad)) if a != b), -1)
                msg = (f"FAIL — {'first' if not first_ok else 'last'} frame header mismatch "
                       f"(SEI1[{_diff_at}]: expected={_expected[_diff_at]:02x} "
                       f"file={_bad[_diff_at]:02x})")
                if log_fn:
                    try:
                        log_fn(f"[Header verify] {msg}")
                    except Exception:
                        pass
                return False, fail_count, total_count, msg
            finally:
                mm.close()
    except Exception as _e:
        msg = f"verify error: {_e}"
        if log_fn:
            try:
                log_fn(f"[Header verify] {msg}")
            except Exception:
                pass
        return False, -1, 0, msg


def _avci_verify_and_deliver(stamped_path: str, clean_path: str,
                              max_attempts: int = 3,
                              log_fn=None,
                              full_scan: bool = False,
                              reencode_fn=None,
                              uid_seed=None,
                              report=None,
                              uid_starts=None) -> tuple:
    """Verifies the header of stamped_path and strips the prefix on pass.

    Args:
        uid_seed: The padding seed the file was first stamped with; a re-patch reuses it so a clip still matches the rest of its stitch job.
        uid_starts: Frame indices where a joined clip starts (see _avci_verify_header).
        report: Optional dict. report['rebuilt'] is set True when this call rewrote the file (a re-patch rewrap or a re-encode), so bytes written into the file before the call are no longer in it.
        full_scan: Callers should pass True (the delivery-gate default) to check every frame. False (first and last only) is a manual override and misses middle-frame corruption.
        reencode_fn: Optional callable() -> bool. It must re-encode from the original source and write its raw (unpatched) output to the STAMPED name, _avci_stamped_name(clean_path), never to clean_path, so an unverified file never sits under the finished delivery name during the re-encode. A callback that writes to clean_path is stamped at once and logged. Returns True/False.

    Verify cost is logged via log_fn: mode, frames, elapsed seconds, MB/s.

    Retry structure (N = max_attempts):
      For each outer cycle (1..N):
        For each inner attempt (1..N):
          Re-run the header patch only (no re-encode) and re-verify.
          Pass at any point -> strip prefix, deliver, return at once.
        If the inner loop is exhausted, cycle < N and reencode_fn is not None:
          Call reencode_fn() to re-encode from source (expensive).
          If the re-encode fails: stop retrying.
      All cycles exhausted -> (False, stamped path); the caller delivers the
      file under its warning name with a yellow warning.
    N=0: verify once, no retries. N=1: one patch attempt, no re-encode
    escalation.

    Returns:
        (ok: bool, final_path: str). Fail closed: any error returns (False, stamped_path).
    """
    import os as _os
    import time as _time

    def _log(m):
        if log_fn:
            try:
                log_fn(m)
            except Exception:
                pass

    def _timed_verify(path, scan_full):
        """Runs the header check and logs mode, frames, elapsed time and MB/s."""
        _mode = "full-scan" if scan_full else "first+last"
        try:
            _fsize = _os.path.getsize(path)
        except Exception:
            _fsize = 0
        _t0 = _time.perf_counter()
        _vok, _vfail, _vtotal, _vmsg = _avci_verify_header(
            path, log_fn=log_fn, full_scan=scan_full, uid_starts=uid_starts)
        _elapsed = _time.perf_counter() - _t0
        if "verified as written" in _vmsg:
            _log("[Header verify] mode=as-written  frames=%d  elapsed=%.3fs" % (_vtotal, _elapsed))
            return _vok, _vfail, _vtotal, _vmsg
        _mb = _fsize / (1024 * 1024)
        _mbps = (_mb / _elapsed) if _elapsed > 0 else 0.0
        _log("[Header verify] mode=%s  frames=%d  elapsed=%.3fs  throughput=%.0f MB/s" % (
            _mode, _vtotal, _elapsed, _mbps))
        return _vok, _vfail, _vtotal, _vmsg

    current = stamped_path
    N = max(0, int(max_attempts))
    _avci50 = None

    if N == 0:
        _log("[Header verify] max_attempts=0: one verify, no retries")
        ok, _, _, msg = _timed_verify(current, full_scan)
        if ok:
            if _avci_strip_unverified_prefix(current, clean_path, log_fn=log_fn):
                _log("[Header verify] PASS -- renamed to '%s'" % _os.path.basename(clean_path))
                return True, clean_path
            return True, current
        _log("[Header verify] FAIL -- %s -- file keeps its warning name (no retries)" % msg)
        return False, current

    outer_cycles = max(1, N)
    inner_attempts = max(1, N)

    for cycle in range(1, outer_cycles + 1):
        if cycle > 1:
            if reencode_fn is None:
                _log("[Header verify] Attempt %d/%d: re-encode not available — not retried." % (cycle, outer_cycles))
                break
            _log("[Header verify] Attempt %d/%d: falling back to full re-encode from source." % (cycle, outer_cycles))
            try:
                _re_ok = reencode_fn()
            except Exception as _re_e:
                _log("[Header verify] Re-encode failed with an error (%s) — not retried." % _re_e)
                break
            if not _re_ok:
                _log("[Header verify] Re-encode failed — not retried.")
                break
            if report is not None:
                report["rebuilt"] = True
            # reencode_fn writes its raw (unpatched) output to the STAMPED name,
            # so for the whole re-encode the only copy on disk carries the error
            # prefix. Writing it to clean_path and stamping afterwards would
            # leave an unpatched, unverified MXF under the finished delivery
            # name for the minutes to an hour a long stitch re-encode takes,
            # collectable as if it were done.
            _re_target = _avci_stamped_name(clean_path)
            if _os.path.exists(_re_target):
                # Drop the superseded stamped copy from the previous cycle when
                # it is a different file; when it is the same path the re-encode
                # already overwrote it.
                if _os.path.exists(current) and current != _re_target:
                    try:
                        _os.remove(current)
                    except Exception:
                        pass
                current = _re_target
            elif _os.path.exists(clean_path):
                # A callback that still writes to the clean delivery name: stamp
                # it at once so an unverified file is not left under the
                # finished name, and log it, since that callback is not meeting
                # the contract.
                _log("[Header verify] Re-encode wrote to the delivery name instead of the "
                     "stamped name -- stamping it now (callback does not follow the contract)")
                if _os.path.exists(current) and current != clean_path:
                    try:
                        _os.remove(current)
                    except Exception:
                        pass
                _re_stamped = _avci_stamp_unverified(clean_path, log_fn=log_fn)
                if _re_stamped != clean_path:
                    current = _re_stamped
            _log("[Header verify] Re-encode complete. Running patch + verify...")

        for attempt in range(1, inner_attempts + 1):
            if cycle == 1 and attempt == 1:
                _log("[Header verify] verifying '%s'..." % _os.path.basename(current))
            elif _avci_is_already_patched(current):
                # The file's own bytes already show a correct header, so the
                # previous verify failure was transient (a lock, a slow read),
                # not a bad patch. Re-patching an already-correct stitched
                # stream is not a no-op: demuxing and rebuilding it can silently
                # drop a whole clip's worth of frames (multi-clip boundaries
                # only). Re-verify directly instead.
                _log("[Header verify] retry %d/%d: header already correct -- "
                     "skipping redundant re-patch, re-verifying" % (
                     attempt, inner_attempts))
            else:
                if _avci50 is None:
                    _avci50 = _is_avci50_file(current)
                if not _avci50[0]:
                    _log("[Header verify] '%s' is not AVC-Intra 50 output "
                         "(%s); the header stamp applies only to AVC-Intra 50, so it is "
                         "not re-stamped. File stays stamped as '%s' and is delivered "
                         "under that warning name. Do NOT send to ingest." % (
                         _os.path.basename(current), _avci50[1], _os.path.basename(current)))
                    return False, current
                _log("[Header verify] retry %d/%d: re-patching header..." % (
                     attempt, inner_attempts))
                try:
                    _patch_ok = srv_avci_patch_mxf(current, log_fn=log_fn, uid_seed=uid_seed)
                except Exception as _pe:
                    _log("[Header verify] Re-patch exception (%s)" % _pe)
                    _patch_ok = False
                if not _patch_ok:
                    _log("[Header verify] Re-patch failed -- continuing to next attempt")
                    continue
                if report is not None:
                    report["rebuilt"] = True
                _log("[Header verify] Re-patch complete. Verifying...")

            ok, _, _, msg = _timed_verify(current, full_scan)
            if ok:
                if _avci_strip_unverified_prefix(current, clean_path, log_fn=log_fn):
                    if cycle == 1 and attempt == 1:
                        _log("[Header verify] PASS -- headers verified, renamed to '%s'"
                             % _os.path.basename(clean_path))
                    else:
                        _log("[Header verify] PASS (retry %d/%d) -- renamed to '%s'"
                             % (attempt, inner_attempts, _os.path.basename(clean_path)))
                    return True, clean_path
                _log("[Header verify] PASS but rename failed -- "
                     "delivering as '%s'" % _os.path.basename(current))
                return True, current
            if cycle == 1 and attempt == 1:
                _log("[Header verify] FAIL -- %s" % msg)
            else:
                _log("[Header verify] FAIL (retry %d/%d) -- %s" % (attempt, inner_attempts, msg))

    _log("[Header verify] Header verification failed after all retry attempts. "
         "The file stays stamped as '%s' and is delivered under that warning name. "
         "Do not send to ingest." % _os.path.basename(current))
    return False, current


def _avci_is_already_patched(mxf_path):
    """True if the MXF video already carries the required header.

    Checks the first frame only, so it is not reliable on a stitched file
    where a later clip might be unpatched. Returns False on any probe error
    so the caller patches anyway.
    """
    cf = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    try:
        r = subprocess.run([str(FFMPEG_EXE), "-v", "error", "-i", mxf_path,
                            "-map", "0:v:0", "-frames:v", "1", "-c", "copy",
                            "-bsf:v", "h264_mp4toannexb", "-f", "h264", "pipe:1"],
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=60,
                           creationflags=cf)
        head = r.stdout or b""
        return head.startswith(_AVCI_SRV_AUD + _AVCI_SRV_SPS)
    except Exception:
        return False


def srv_avci_patch_mxf(mxf_path, log_fn=None, out_path=None, uid_seed=None):
    """Patches the AVC-I header bytes and rewraps the MXF in place.

    Post-encode stage for AVC-I output: swaps in the required header bytes
    and rewraps, preserving audio and source timecode. Returns True on
    success; the original file is left untouched on any failure.
    """
    import os as _os
    import sys as _sys
    import subprocess as _sp
    import time as _time_avci

    def _log(m):
        if log_fn:
            try:
                log_fn(m)
            except Exception:
                pass

    _cf = _sp.CREATE_NO_WINDOW if _sys.platform == "win32" else 0
    # out_path writes the patched MXF elsewhere so the caller can hold a
    # lock on the original and swap it in later. None patches in place.
    _in_place = (out_path is None)
    tmp_out = (_os.path.splitext(mxf_path)[0] + "._avci_out.mxf") if _in_place else out_path
    _success = False
    p1 = p2 = p3 = None
    try:
        tc = "00:00:00:00"
        try:
            r = _sp.run([str(FFPROBE_EXE), "-v", "error", "-show_entries",
                         "format_tags=timecode", "-of", "default=nw=1:nk=1", mxf_path],
                        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30, creationflags=_cf)
            if r.stdout.strip():
                tc = r.stdout.strip()
        except Exception:
            pass
        import tempfile as _tempfile
        _err1_f = _tempfile.NamedTemporaryFile(delete=False, suffix=".fflog")
        _err1_f.close()
        _err2_f = _tempfile.NamedTemporaryFile(delete=False, suffix=".fflog")
        _err2_f.close()
        _err1_path = _err1_f.name
        _err2_path = _err2_f.name
        _err3_f = _tempfile.NamedTemporaryFile(delete=False, suffix=".fflog")
        _err3_f.close()
        _err3_path = _err3_f.name
        _mux_cmd = [str(FFMPEG_EXE), "-y", "-loglevel", "error",
                    "-r", "25", "-f", "h264", "-i", "pipe:0", "-i", mxf_path,
                    "-map", "0:v:0", "-map", "1:a", "-c:v", "copy", "-c:a", "copy",
                    "-field_order", "tt", "-aspect", "16:9", "-color_range", "tv", "-timecode", tc,
                    "-f", "mxf", tmp_out]
        _rewrap_cmd, _nut_mux = _avci_nut_rewrap_split(_mux_cmd)
        if _nut_mux is not None:
            _mux_cmd = _nut_mux
        p1 = _sp.Popen([str(FFMPEG_EXE), "-y", "-loglevel", "error", "-i", mxf_path,
                        "-map", "0:v:0", "-c", "copy", "-bsf:v", "h264_mp4toannexb",
                        "-f", "h264", "pipe:1"],
                       stdout=_sp.PIPE, stderr=open(_err1_path, "wb"), creationflags=_cf)
        if _rewrap_cmd is not None:
            p3 = _sp.Popen(_rewrap_cmd, stdin=_sp.PIPE, stdout=_sp.PIPE,
                           stderr=open(_err3_path, "wb"), creationflags=_cf)
            p2 = _sp.Popen(_mux_cmd, stdin=p3.stdout, stdout=_sp.DEVNULL,
                           stderr=open(_err2_path, "wb"), creationflags=_cf)
            p3.stdout.close()
        else:
            p2 = _sp.Popen(_mux_cmd, stdin=_sp.PIPE, stdout=_sp.DEVNULL,
                           stderr=open(_err2_path, "wb"), creationflags=_cf)
        _sink = p3.stdin if p3 is not None else p2.stdin
        _avci_stream_patch(p1.stdout.read, _sink.write,
                           header=_avci_build_patch_header(uid_seed))
        try:
            p1.stdout.close()
        except Exception:
            pass
        try:
            _sink.close()
        except Exception:
            pass
        rc1 = p1.wait()
        rc3 = p3.wait() if p3 is not None else 0
        rc2 = p2.wait()
        # Log ffmpeg stderr regardless of exit code; DEVNULL would hide
        # misbehaviour.
        for _p_rc, _p_label, _p_errpath in (
                (rc1, "demux(p1)", _err1_path), (rc3, "rewrap(p3)", _err3_path),
                (rc2, "remux(p2)", _err2_path)):
            try:
                with open(_p_errpath, "r", encoding="utf-8", errors="replace") as _ef:
                    _lines = _ef.read().splitlines()
                if _lines or _p_rc not in (0, None):
                    _tail = _lines[-40:] if len(_lines) > 40 else _lines
                    _log("[AVC-I] ffmpeg %s stderr (rc=%s):\n%s"
                         % (_p_label, _p_rc, "\n".join(_tail)))
            except Exception:
                pass
        if rc1 not in (0, None) or rc2 not in (0, None) or rc3 not in (0, None):
            raise RuntimeError("ffmpeg demux/rewrap/mux returned %s/%s/%s" % (rc1, rc3, rc2))
        if _in_place:
            # Retry the in-place replace with backoff. A freshly written file
            # can be briefly locked by another process, and the patch must
            # succeed instead of leaving a file with the libx264 header.
            _last_rep = None
            for _attempt in range(12):
                try:
                    _os.replace(tmp_out, mxf_path)
                    _last_rep = None
                    break
                except PermissionError as _re:
                    _last_rep = _re
                    _wait = min(5.0, 0.5 * (_attempt + 1))
                    _log("[AVC-I] replace locked (attempt %d/12): %s — retrying in %.1fs"
                         % (_attempt + 1, _re, _wait))
                    _time_avci.sleep(_wait)
                except OSError as _re:
                    # Logged too: a stuck file replace must never fail
                    # silently.
                    _last_rep = _re
                    _wait = min(5.0, 0.5 * (_attempt + 1))
                    _log("[AVC-I] replace locked (OSError attempt %d/12): %s — retrying in %.1fs"
                         % (_attempt + 1, _re, _wait))
                    _time_avci.sleep(_wait)
            if _last_rep is not None:
                raise _last_rep
        # out_path mode: the patched MXF is already at out_path (= tmp_out);
        # the caller swaps it into the final name after releasing its file
        # lock.
        _success = True
        _log("[AVC-I] server-compatible AVC-Intra 50 written (streaming): %s"
             % _os.path.basename(mxf_path if _in_place else out_path))
        return True
    except Exception as _e:
        _log("[AVC-I] post-process FAILED (%s) - left libx264-header MXF in place" % _e)
        for _pp in (p1, p2, p3):
            try:
                if _pp and _pp.poll() is None:
                    _pp.kill()
            except Exception:
                pass
        return False
    finally:
        # Delete the stderr capture temp files regardless of outcome.
        for _ef_path in (locals().get("_err1_path"), locals().get("_err2_path"),
                         locals().get("_err3_path")):
            if _ef_path:
                try:
                    _os.remove(_ef_path)
                except Exception:
                    pass
        # In-place mode always removes the temp file. out_path mode removes
        # it only on failure; a successful one is left for the caller to
        # swap in.
        if _in_place or not _success:
            try:
                if _os.path.exists(tmp_out):
                    _os.remove(tmp_out)
            except Exception:
                pass


# ============================================================================
# BEGIN VERBATIM: converter/avci_mxf.py (whole file, unmodified)
# ============================================================================

# MOPS Converter part: AVC-I stream patching, MXF verification and delivery (byte level).
# Executed in order into the app's namespace by the entry file (see _MOPS_PARTS there).

_MXF_TAIL_SCAN     = 4 << 20  # Bytes of file tail to search.


def _mxf_is_finalised(mxf_path: str) -> tuple:
    """Returns whether an MXF was closed properly or left unfinalised.

    An interrupted write (cancelled encode, crash, stopped copy) leaves it
    unfinalised. Scans only the last few MB for the Footer Partition pack key
    and the Random Index Pack that normally follows it. Read-only, no decode,
    one short read.

    Container-level, so valid for every MXF output format (AVC-I 50, AVC-I 100,
    XAVC, DVCPRO HD); says nothing about MP4.

    Fails open: an unreadable or tiny file returns True with a detail note,
    because a false 'truncated' verdict would send a good file through a
    needless rewrap.

    Returns:
        (finalised: bool, detail: str).
    """
    try:
        size = os.path.getsize(mxf_path)
        if size <= 0:
            return True, "could not check (file is empty)"
        tail_n = min(size, _MXF_TAIL_SCAN)
        with open(mxf_path, "rb") as fh:
            fh.seek(size - tail_n)
            tail = fh.read(tail_n)
    except Exception as exc:
        return True, f"could not check ({exc})"

    has_footer = False
    has_rip = False
    idx = 0
    while True:
        idx = tail.find(_MXF_PARTITION_KEY, idx)
        if idx < 0:
            break
        kind = tail[idx + 13] if idx + 13 < len(tail) else -1
        if kind == _MXF_FOOTER_KIND:
            has_footer = True
        elif kind == _MXF_RIP_KIND:
            has_rip = True
        idx += 1

    if has_footer:
        return True, "footer partition present"
    return False, ("no footer partition in the scanned tail — the file was "
                   "never closed, so it carries no duration and no index"
                   + ("" if has_rip else " (and no random index pack)"))


def _avci_lock_no_move(path):
    """Opens a Windows handle that blocks move, rename and delete but allows read.

    Stops the file being taken before it is fully written. Returns None on
    non-Windows or failure; finalize still proceeds.
    """
    if sys.platform != "win32":
        return None
    try:
        import ctypes, ctypes.wintypes as _wt
        _k32 = ctypes.windll.kernel32
        _k32.CreateFileW.argtypes = [_wt.LPCWSTR, _wt.DWORD, _wt.DWORD,
                                     ctypes.c_void_p, _wt.DWORD, _wt.DWORD, _wt.HANDLE]
        _k32.CreateFileW.restype = _wt.HANDLE
        _GENERIC_READ = 0x80000000
        _FILE_SHARE_READ = 0x00000001  # Readers OK (ffmpeg); not write/delete.
        _OPEN_EXISTING = 3
        _FILE_ATTR_NORMAL = 0x00000080
        _INVALID = ctypes.c_void_p(-1).value
        h = _k32.CreateFileW(path, _GENERIC_READ, _FILE_SHARE_READ,
                             None, _OPEN_EXISTING, _FILE_ATTR_NORMAL, None)
        if h is None or h == 0 or h == _INVALID:
            return None
        return h
    except Exception:
        return None


def _avci_unlock(handle):
    """Releases an _avci_lock_no_move handle (CloseHandle). Safe on None."""
    if not handle:
        return
    try:
        import ctypes, ctypes.wintypes as _wt
        _k32 = ctypes.windll.kernel32
        _k32.CloseHandle.argtypes = [_wt.HANDLE]
        _k32.CloseHandle.restype = _wt.BOOL
        _k32.CloseHandle(_wt.HANDLE(handle))
    except Exception:
        pass


# ============================================================================
# END VERBATIM
# ============================================================================

