# GFX Credit and Photo

A static web page that makes two kinds of graphics files. Everything runs inside the browser: the picture is never
uploaded anywhere.

## Credit

1. Paste a post or profile link (X, Reddit, Instagram, Facebook, YouTube, TikTok) and press **Read**, or pick the
   platform and type the name.
2. Choose the style and corner.
3. **Download PNG** saves one transparent 1920x1080 picture of the credit.
   **Download MXF** saves the FILL and MATTE MXF pair (AVC-Intra Class 50, 1080 50i) from one click.

## Photo

1. Drop a picture on the page, paste one (Ctrl+V), or click to choose a file.
2. Set the picture options if needed (default: 12 seconds with a slow zoom; a picture that is not 16:9 gets a blurred
   background).
3. Press **Download MXF** (AVC-Intra Class 50, 1080 50i) or **Download MP4** (H.264, 8 Mbps, 1080 50i). One click builds
   the file and saves it; a small "save again" link stays in case the browser blocked the download.

## Limits

- Picture files up to 100 MB. Pictures above 32 megapixels are scaled down automatically (up to 300 MP).
- JPEG XL, Radiance HDR, WBMP, EXR and ZIP-compressed TIFF pictures cannot be read: convert them to PNG, JPEG or an
  uncompressed / LZW TIFF first.
- A job needs up to about 4 GB of browser memory. Close other tabs if the page reports it ran out of memory;
  phones may not have enough.
- Works best in a current desktop Chrome, Edge or Firefox. Browsers that cannot run the fast engine use a slower
  compatibility mode.

## Licence

Proprietary, all rights reserved (see LICENSE). Bundled third-party components and their licences: NOTICE,
THIRD_PARTY_NOTICES.txt, licenses/ and vendor/ffmpeg-n9.0.2/BUILD-NOTES.txt.
