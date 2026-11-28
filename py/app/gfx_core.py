"""Browser-port SHIM standing in for the original app/gfx_core.py.

The original gfx_core.py is the 390 KB Pillow renderer module for the other
generators; photo.py and encode.py only reach for the three names below.
Values are copied from the original (CAPTION_FPS = 25, FFMPEG_EXE default).
This file is NOT part of the frozen byte layer.
"""
import os
import tempfile
from pathlib import Path

CAPTION_FPS = 25
FFMPEG_EXE = "ffmpeg"


def _mops_tmp_dir():
    folder = Path(tempfile.gettempdir()) / "mops_gfx"
    folder.mkdir(parents=True, exist_ok=True)
    return str(folder)
