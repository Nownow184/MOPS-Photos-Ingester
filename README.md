# Credit generator - static web port

A self-contained static page that makes the MOPS GFX Web "Credit" graphic: the platform
icon beside the poster's name, as a **FILL** PNG (RGBA on transparent) and a **MATTE** PNG
(same shape, white on black), both 1920x1080. Plain HTML/CSS/JS, no server, no build step,
no npm packages, no CDN, and **no network requests of any kind**.

## How to open it

- Easiest: double-click `index.html` (works from `file://`, no server needed).
- On GitHub Pages: push these files (`index.html`, `style.css`, `credit.js`, `ui.js`) to a
  repo and enable Pages. The `_compare` folder is test scaffolding and can be left out.
- Optional presets in the address bar: `index.html?site=youtube&credit=BBCNews&style=C&corner=tl`
  (also `link=<url>`).

## Using it

1. Paste a post/profile link (or `@name`, `r/name`, `u/name`) and press Read, or just type the
   credit. Pick the platform, the style (A-E) and the top-left / top-right corner.
2. The preview shows the whole frame plus a native-pixel close-up. "Show MATTE" previews the matte.
3. Download FILL and MATTE. Names look like `credit_youtube_BBCNews_C_tl_FILL.png`.

If a link identifies the platform but not the poster (YouTube watch link, Instagram reel or
post, TikTok share link, redd.it, t.co, fb.watch ...) the page says so and asks you to type the
username. It never looks anything up.

## What was ported (from `gfx_core.py`, the `_sc_*` section)

- Platform specs (colours, Instagram's 10-stop gradient, locked X/TikTok black, prefixes) and the
  six brand marks as SVG path data, drawn with `Path2D`.
- Geometry: Apple-style squircle chip (exponent 5), partly-rounded brand block, strap with the
  two-tone sheen, all five variants A-E (proud chip, inset chip, dark bar, light bar, 2-line
  kicker), the Custom platform (no icon, text exactly as typed, colour of your choice).
- Rendering at 4x supersample, drop shadow from the shape's own alpha (Gaussian-style box blur;
  including the original's quirk that the shadow alpha is applied twice), then a Lanczos-3
  premultiplied downscale written out in JS to mirror PIL's `resize`.
- 1920x1080 frame, strap anchored at x=204 / y=117 (mirrored for top-right).
- FILL / MATTE from one rendered frame, so they cannot misalign.
- Offline link parsing for X, Reddit, Instagram, Facebook, YouTube, TikTok and bare names.

## How it differs from the Python original

- **Typeface.** The original draws the handle in a bundled, licensed house typeface. That font is
  NOT included and was not copied. This port uses a generic bold system stack
  (`"Segoe UI", "Helvetica Neue", Arial, ...`; see `FONT_STACK` at the top of `credit.js`).
  **Glyph shapes, widths and spacing will not match the on-air face**, so the strap length and
  text look differ from the original, and differ between operating systems/browsers.
- **No yt-dlp lookup** (the original's optional online lookup is not ported, by design).
- **No video**: no AVC-Intra, MXF, ffmpeg, length/duration. PNG stills only.
- **FILL is transparent RGBA.** The original's FILL is the frame composited over black; the
  MATTE is the same as the original. (`Credit.fillMatte()` also returns a `fillOverBlack`
  canvas if you want the original form.)
- Bare `@name` keeps the platform you selected (the original reports "not recognised"). `u/name`
  is credited as `u/name`; the original would show `r/name` for a user.
- Not ported: the tracking-parameter stripping / canonical URL (unused by the UI), the Custom
  platform's name field (it only fed an unused chip letter), bottom corners, job queue, history,
  spell-check, and the Subtitle/TAB/Quote/Photo tabs.
- Canvas anti-aliasing and font rasterisation are the browser's, not PIL's, and curves are true
  curves rather than flattened polygons, so edges differ by a few grey levels (measured below).

## Verification that was done

Rendered 24 cases (X, Reddit, Instagram, Facebook, YouTube, TikTok, Custom; styles A-E; both
corners) in headless Chrome and with the original Python renderer (extracted, read-only, into
`_compare/sc_orig_extract.py`; run with the original environment's Python, with the house font
replaced by Segoe UI Bold so both sides use the same face). Results of `_compare/compare*.py`:

- Strap left edge, top and bottom coincide exactly in every case (x=204,y=117..181 etc.).
  The right end of the strap is 2-4 px shorter in JS (browser text width vs PIL text width with the same font).
- Over the icon block area (shape, colour field, gradient, glyph, sheen), mean absolute
  difference is about 1.4 / 255 across cases (0.4 to 2.0); 1-5% of pixels differ by more than 16
  levels, all on anti-aliased edges. The two Custom cases score higher only because they have no
  icon, so the window contains text.
- Looked at side-by-side crops: the JS and Python output are visually the same apart from the
  few-pixel text shift. This is not pixel parity and is not claimed to be.

Not verified: other browsers/OSes (only Chrome 158 on Windows, with Segoe UI), the real house
typeface, and any use of the output on air.
