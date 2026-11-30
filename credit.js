/*
 * MOPS GFX Web - Credit feature, static JavaScript port.
 *
 * Port of the "Credit" renderer and offline link parser from the Python
 * original (gfx_core.py, the _sc_* section). Canvas 2D only; no network
 * requests, no dependencies, no build step.
 *
 * Differences that matter are listed in README.md. The most important one:
 * the original draws the handle in a licensed house typeface that is NOT
 * included here. This port uses a generic bold system font stack, so text
 * widths and letter shapes differ from the on-air original.
 *
 * Exposes window.Credit = { SITES, SITE_ORDER, SITE_LABELS, VARIANTS,
 *   parseLink, render, fillMatte, FONT_STACK, ... }.
 */
(function (global) {
  'use strict';

  // ------------------------------------------------------------------
  // constants (final-frame pixels unless noted)
  // ------------------------------------------------------------------
  const FRAME_W = 1920;
  const FRAME_H = 1080;
  const EDGE_X = 112;          // leading edge inset (mirrored for top-right); Converter v1.3.20.31 (was 204)
  const TOP_Y = 117;           // strap top edge from the top of the frame
  const SS = 4;                // supersample factor, as in the original
  const CHIP_EXPONENT = 5.0;   // squircle exponent (Apple-style continuous corner)

  // Generic stand-in for the licensed on-air typeface. Edit here to try another.
  const FONT_STACK = '"Segoe UI", "Helvetica Neue", Helvetica, Arial, "Liberation Sans", "Noto Sans", sans-serif';
  const FONT_WEIGHT = 700;

  // ------------------------------------------------------------------
  // platform identities (colours are the brands' published values)
  // ------------------------------------------------------------------
  const CUSTOM_DEFAULT_BG = '#FF0800';   // house red (Converter SC_CUSTOM_DEFAULT_BG), was blue #2B6CB0
  const SITES = {
    x: { name: 'X', bg: '#000000', chip: '#000000', glyph: '#FFFFFF', fg: '#FFFFFF', prefix: '@', locked: true },
    reddit: { name: 'Reddit', bg: '#FF4500', chip: '#FF4500', glyph: '#FFFFFF', fg: '#FFFFFF', prefix: 'r/' },
    instagram: {
      name: 'Instagram', bg: '#C13584', chip: null, glyph: '#FFFFFF', fg: '#FFFFFF', prefix: '@',
      // the official 10-stop gradient: top-right blue -> bottom-left yellow
      gradient: [[0.00, '#405DE6'], [0.11, '#5851DB'], [0.22, '#833AB4'], [0.33, '#C13584'],
                 [0.44, '#E1306C'], [0.55, '#FD1D1D'], [0.66, '#F56040'], [0.77, '#F77737'],
                 [0.88, '#FCAF45'], [1.00, '#FFDC80']],
    },
    facebook: { name: 'Facebook', bg: '#1877F2', chip: '#1877F2', glyph: '#FFFFFF', fg: '#FFFFFF', prefix: '' },
    youtube: { name: 'YouTube', bg: '#FF0033', chip: '#FF0033', glyph: '#FFFFFF', fg: '#FFFFFF', prefix: '@' },
    tiktok: { name: 'TikTok', bg: '#131313', chip: '#131313', glyph: '#FFFFFF', fg: '#FFFFFF', prefix: '@', locked: true },
    // operator-defined platform: no mark we may invent, so no icon block at all
    custom: { name: 'Custom', bg: CUSTOM_DEFAULT_BG, chip: CUSTOM_DEFAULT_BG, glyph: '#FFFFFF', fg: '#FFFFFF', prefix: '' },
  };
  const SITE_ORDER = ['x', 'reddit', 'instagram', 'facebook', 'youtube', 'tiktok', 'custom'];
  const SITE_LABELS = {
    x: 'X', reddit: 'Reddit', instagram: 'Instagram', facebook: 'Facebook',
    youtube: 'YouTube', tiktok: 'TikTok', custom: 'Custom...',
  };
  const VARIANT_LABELS = {
    A: 'A  Proud chip', B: 'B  Inset chip', C: 'C  Dark bar', D: 'D  Light bar', E: 'E  Kicker, 2 line',
  };

  // Platform marks: the monochrome single-path logomarks (Simple Icons, MIT),
  // viewBox 0 0 24 24, exactly the path data the original bundles as SVG files.
  const GLYPH_PATHS = {
    x: 'M14.234 10.162 22.977 0h-2.072l-7.591 8.824L7.251 0H.258l9.168 13.343L.258 24H2.33l8.016-9.318L16.749 24h6.993zm-2.837 3.299-.929-1.329L3.076 1.56h3.182l5.965 8.532.929 1.329 7.754 11.09h-3.182z',
    reddit: 'M12 0C5.373 0 0 5.373 0 12c0 3.314 1.343 6.314 3.515 8.485l-2.286 2.286C.775 23.225 1.097 24 1.738 24H12c6.627 0 12-5.373 12-12S18.627 0 12 0Zm4.388 3.199c1.104 0 1.999.895 1.999 1.999 0 1.105-.895 2-1.999 2-.946 0-1.739-.657-1.947-1.539v.002c-1.147.162-2.032 1.15-2.032 2.341v.007c1.776.067 3.4.567 4.686 1.363.473-.363 1.064-.58 1.707-.58 1.547 0 2.802 1.254 2.802 2.802 0 1.117-.655 2.081-1.601 2.531-.088 3.256-3.637 5.876-7.997 5.876-4.361 0-7.905-2.617-7.998-5.87-.954-.447-1.614-1.415-1.614-2.538 0-1.548 1.255-2.802 2.803-2.802.645 0 1.239.218 1.712.585 1.275-.79 2.881-1.291 4.64-1.365v-.01c0-1.663 1.263-3.034 2.88-3.207.188-.911.993-1.595 1.959-1.595Zm-8.085 8.376c-.784 0-1.459.78-1.506 1.797-.047 1.016.64 1.429 1.426 1.429.786 0 1.371-.369 1.418-1.385.047-1.017-.553-1.841-1.338-1.841Zm7.406 0c-.786 0-1.385.824-1.338 1.841.047 1.017.634 1.385 1.418 1.385.785 0 1.473-.413 1.426-1.429-.046-1.017-.721-1.797-1.506-1.797Zm-3.703 4.013c-.974 0-1.907.048-2.77.135-.147.015-.241.168-.183.305.483 1.154 1.622 1.964 2.953 1.964 1.33 0 2.47-.81 2.953-1.964.057-.137-.037-.29-.184-.305-.863-.087-1.795-.135-2.769-.135Z',
    instagram: 'M7.0301.084c-1.2768.0602-2.1487.264-2.911.5634-.7888.3075-1.4575.72-2.1228 1.3877-.6652.6677-1.075 1.3368-1.3802 2.127-.2954.7638-.4956 1.6365-.552 2.914-.0564 1.2775-.0689 1.6882-.0626 4.947.0062 3.2586.0206 3.6671.0825 4.9473.061 1.2765.264 2.1482.5635 2.9107.308.7889.72 1.4573 1.388 2.1228.6679.6655 1.3365 1.0743 2.1285 1.38.7632.295 1.6361.4961 2.9134.552 1.2773.056 1.6884.069 4.9462.0627 3.2578-.0062 3.668-.0207 4.9478-.0814 1.28-.0607 2.147-.2652 2.9098-.5633.7889-.3086 1.4578-.72 2.1228-1.3881.665-.6682 1.0745-1.3378 1.3795-2.1284.2957-.7632.4966-1.636.552-2.9124.056-1.2809.0692-1.6898.063-4.948-.0063-3.2583-.021-3.6668-.0817-4.9465-.0607-1.2797-.264-2.1487-.5633-2.9117-.3084-.7889-.72-1.4568-1.3876-2.1228C21.2982 1.33 20.628.9208 19.8378.6165 19.074.321 18.2017.1197 16.9244.0645 15.6471.0093 15.236-.005 11.977.0014 8.718.0076 8.31.0215 7.0301.0839m.1402 21.6932c-1.17-.0509-1.8053-.2453-2.2287-.408-.5606-.216-.96-.4771-1.3819-.895-.422-.4178-.6811-.8186-.9-1.378-.1644-.4234-.3624-1.058-.4171-2.228-.0595-1.2645-.072-1.6442-.079-4.848-.007-3.2037.0053-3.583.0607-4.848.05-1.169.2456-1.805.408-2.2282.216-.5613.4762-.96.895-1.3816.4188-.4217.8184-.6814 1.3783-.9003.423-.1651 1.0575-.3614 2.227-.4171 1.2655-.06 1.6447-.072 4.848-.079 3.2033-.007 3.5835.005 4.8495.0608 1.169.0508 1.8053.2445 2.228.408.5608.216.96.4754 1.3816.895.4217.4194.6816.8176.9005 1.3787.1653.4217.3617 1.056.4169 2.2263.0602 1.2655.0739 1.645.0796 4.848.0058 3.203-.0055 3.5834-.061 4.848-.051 1.17-.245 1.8055-.408 2.2294-.216.5604-.4763.96-.8954 1.3814-.419.4215-.8181.6811-1.3783.9-.4224.1649-1.0577.3617-2.2262.4174-1.2656.0595-1.6448.072-4.8493.079-3.2045.007-3.5825-.006-4.848-.0608M16.953 5.5864A1.44 1.44 0 1 0 18.39 4.144a1.44 1.44 0 0 0-1.437 1.4424M5.8385 12.012c.0067 3.4032 2.7706 6.1557 6.173 6.1493 3.4026-.0065 6.157-2.7701 6.1506-6.1733-.0065-3.4032-2.771-6.1565-6.174-6.1498-3.403.0067-6.156 2.771-6.1496 6.1738M8 12.0077a4 4 0 1 1 4.008 3.9921A3.9996 3.9996 0 0 1 8 12.0077',
    facebook: 'M9.101 23.691v-7.98H6.627v-3.667h2.474v-1.58c0-4.085 1.848-5.978 5.858-5.978.401 0 .955.042 1.468.103a8.68 8.68 0 0 1 1.141.195v3.325a8.623 8.623 0 0 0-.653-.036 26.805 26.805 0 0 0-.733-.009c-.707 0-1.259.096-1.675.309a1.686 1.686 0 0 0-.679.622c-.258.42-.374.995-.374 1.752v1.297h3.919l-.386 2.103-.287 1.564h-3.246v8.245C19.396 23.238 24 18.179 24 12.044c0-6.627-5.373-12-12-12s-12 5.373-12 12c0 5.628 3.874 10.35 9.101 11.647Z',
    youtube: 'M23.498 6.186a3.016 3.016 0 0 0-2.122-2.136C19.505 3.545 12 3.545 12 3.545s-7.505 0-9.377.505A3.017 3.017 0 0 0 .502 6.186C0 8.07 0 12 0 12s0 3.93.502 5.814a3.016 3.016 0 0 0 2.122 2.136c1.871.505 9.376.505 9.376.505s7.505 0 9.377-.505a3.015 3.015 0 0 0 2.122-2.136C24 15.93 24 12 24 12s0-3.93-.502-5.814zM9.545 15.568V8.432L15.818 12l-6.273 3.568z',
    tiktok: 'M12.525.02c1.31-.02 2.61-.01 3.91-.02.08 1.53.63 3.09 1.75 4.17 1.12 1.11 2.7 1.62 4.24 1.79v4.03c-1.44-.05-2.89-.35-4.2-.97-.57-.26-1.1-.59-1.62-.93-.01 2.92.01 5.84-.02 8.75-.08 1.4-.54 2.79-1.35 3.94-1.31 1.92-3.58 3.17-5.91 3.21-1.43.08-2.86-.31-4.08-1.03-2.02-1.19-3.44-3.37-3.65-5.71-.02-.5-.03-1-.01-1.49.18-1.9 1.12-3.72 2.58-4.96 1.66-1.44 3.98-2.13 6.15-1.72.02 1.48-.04 2.96-.04 4.44-.99-.32-2.15-.23-3.02.37-.63.41-1.11 1.04-1.36 1.75-.21.51-.15 1.07-.14 1.61.24 1.64 1.82 3.02 3.5 2.87 1.12-.01 2.19-.66 2.77-1.61.19-.33.4-.67.41-1.06.1-1.79.06-3.57.07-5.36.01-4.03-.01-8.05.02-12.07z',
  };
  const GLYPH_VIEWBOX = 24;
  const GLYPH_PATH2D = {};
  function glyphPath(site) {
    if (!GLYPH_PATHS[site]) { return null; }
    if (!GLYPH_PATH2D[site]) { GLYPH_PATH2D[site] = new Path2D(GLYPH_PATHS[site]); }
    return GLYPH_PATH2D[site];
  }

  // ------------------------------------------------------------------
  // small helpers
  // ------------------------------------------------------------------
  /** Python-style round(): halves go to the even neighbour (inputs here are >= 0). */
  function pyRound(x) {
    const r = Math.round(x);
    return (Math.abs(x % 1) === 0.5 && r % 2 !== 0) ? r - 1 : r;
  }

  function hexRgb(s, dflt) {
    dflt = dflt || [255, 255, 255];
    let t = String(s == null ? '' : s).trim().replace(/^#+/, '');
    if (t.length === 3) { t = t.split('').map((c) => c + c).join(''); }
    if (!/^[0-9a-fA-F]{6}$/.test(t)) { return dflt; }
    return [parseInt(t.slice(0, 2), 16), parseInt(t.slice(2, 4), 16), parseInt(t.slice(4, 6), 16)];
  }
  /** WCAG relative luminance of an [r,g,b] colour (Converter _sc_rel_lum). */
  function relLum(rgb) {
    const lin = (c) => { c = c / 255.0; return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4); };
    return 0.2126 * lin(rgb[0]) + 0.7152 * lin(rgb[1]) + 0.0722 * lin(rgb[2]);
  }
  /**
   * The brand colour moved toward white (black on a light bar) in 20 steps until it reaches the
   * target WCAG contrast against the bar (Converter _sc_kicker_colour).
   */
  function kickerColour(base, bar, target) {
    target = target == null ? 8.0 : target;
    const lb = relLum(bar);
    const far = lb < 0.5 ? [255, 255, 255] : [0, 0, 0];
    let col = base.slice(0, 3);
    for (let i = 0; i <= 20; i++) {
      col = lerp(base.slice(0, 3), far, i / 20.0);
      const lc = relLum(col);
      const hi = Math.max(lc, lb), lo = Math.min(lc, lb);
      if ((hi + 0.05) / (lo + 0.05) >= target) { break; }
    }
    return col;
  }
  function rgbCss(c, a) { return a == null ? `rgb(${c[0]},${c[1]},${c[2]})` : `rgba(${c[0]},${c[1]},${c[2]},${a})`; }
  function lerp(a, b, t) {
    t = Math.max(0, Math.min(1, +t));
    return [0, 1, 2].map((i) => pyRound(a[i] + (b[i] - a[i]) * t));
  }

  function makeCanvas(w, h) {
    const c = document.createElement('canvas');
    c.width = Math.max(1, w | 0);
    c.height = Math.max(1, h | 0);
    return c;
  }
  function ctx2d(c) { return c.getContext('2d', { willReadFrequently: true }); }

  // ------------------------------------------------------------------
  // geometry: point lists, identical in construction to the original
  // ------------------------------------------------------------------
  function squirclePoints(x, y, side, n, exponent) {
    const cx = x + side / 2, cy = y + side / 2, r = side / 2, pts = [];
    for (let i = 0; i < n; i++) {
      const th = 2 * Math.PI * i / n, ct = Math.cos(th), st = Math.sin(th);
      const u = Math.sign(ct || 1) * Math.pow(Math.abs(ct), 2 / exponent);
      const v = Math.sign(st || 1) * Math.pow(Math.abs(st), 2 / exponent);
      pts.push([cx + r * u, cy + r * v]);
    }
    return pts;
  }

  /** Rounded rect where only the named corners ('tl','tr','br','bl') curve. */
  function partialRoundPoints(x, y, w, h, r, corners, n) {
    n = n || 40;
    r = Math.max(0, Math.min(+r, Math.min(w, h) / 2));
    const spec = [
      ['tr', x + w - r, y + r, -90, 0, [x + w, y]],
      ['br', x + w - r, y + h - r, 0, 90, [x + w, y + h]],
      ['bl', x + r, y + h - r, 90, 180, [x, y + h]],
      ['tl', x + r, y + r, 180, 270, [x, y]],
    ];
    const pts = [];
    for (const [name, cx, cy, a0, a1, sharp] of spec) {
      if (corners.indexOf(name) >= 0 && r > 0) {
        for (let i = 0; i <= n; i++) {
          const a = (a0 + (a1 - a0) * i / n) * Math.PI / 180;
          pts.push([cx + r * Math.cos(a), cy + r * Math.sin(a)]);
        }
      } else {
        pts.push(sharp);
      }
    }
    return pts;
  }
  const ALL_CORNERS = ['tl', 'tr', 'br', 'bl'];

  function polyPath(ctx, pts) {
    ctx.beginPath();
    ctx.moveTo(pts[0][0], pts[0][1]);
    for (let i = 1; i < pts.length; i++) { ctx.lineTo(pts[i][0], pts[i][1]); }
    ctx.closePath();
  }

  // ------------------------------------------------------------------
  // site spec / options
  // ------------------------------------------------------------------
  function siteSpec(site, opts) {
    const spec = Object.assign({}, SITES[site] || SITES.custom);
    const cust = (opts && opts.custom) || null;
    if (site === 'custom' && cust) {
      const col = cust.bg || CUSTOM_DEFAULT_BG;
      spec.bg = col;
      spec.chip = col;
      spec.prefix = cust.prefix != null ? cust.prefix : spec.prefix;
      if (cust.name) { spec.name = cust.name; }
    } else if (!spec.locked && opts && opts.brandBg) {
      // user-chosen brand colour on any unlocked platform (replaces a gradient too)
      spec.bg = opts.brandBg;
      spec.chip = opts.brandBg;
      delete spec.gradient;
    }
    return spec;
  }

  /** A hex colour string when `s` is a usable override, else null. */
  function colourOverride(s) {
    return /^#?[0-9a-fA-F]{6}$/.test(String(s == null ? '' : s).trim()) ? String(s).trim() : null;
  }
  /** RGB for an optional text-colour override, else the style's own default. */
  function textRgb(o, dflt) {
    const c = colourOverride(o.textColour);
    return c ? hexRgb(c) : dflt;
  }

  function resolveOpts(site, opts) {
    const spec = siteSpec(site, opts);
    const o = {
      cap: 26,        // capital height of the handle, final px
      h: 64,          // strap height, final px
      radius: 10,     // strap corner radius, final px
      kicker: 'CREDIT',
      upper: false,
      bg: spec.bg,
      fg: spec.fg,
      bar: '#111111',
      shadow: true,
      noChip: site === 'custom',
    };
    Object.assign(o, opts || {});
    if (spec.locked) { o.bg = spec.bg; }   // X / TikTok: no invented colour field
    return o;
  }

  function handleText(site, handle, o) {
    const spec = siteSpec(site, o);
    const raw = String(handle == null ? '' : handle).trim();
    const mode = o.prefixMode || 'auto';
    // None, and Custom in automatic mode, render EXACTLY what was typed: nothing added or stripped.
    if (mode === 'none' || (site === 'custom' && mode !== 'text')) { return o.upper ? raw.toUpperCase() : raw; }
    let h = raw.replace(/^@+/, '');
    let pre;
    if (mode === 'text') {
      // a chosen prefix replaces any leading @, r/ or u/ already typed
      pre = String(o.prefixText == null ? '' : o.prefixText);
      h = h.replace(/^[ru]\//i, '');
    } else if (site === 'reddit' && ['r/', 'u/'].indexOf(h.slice(0, 2).toLowerCase()) >= 0) {
      pre = h.slice(0, 2);
      h = h.slice(2);
    } else {
      pre = spec.prefix != null ? spec.prefix : '@';
    }
    const t = pre + h;
    return o.upper ? t.toUpperCase() : t;
  }

  // ------------------------------------------------------------------
  // building blocks
  // ------------------------------------------------------------------
  /**
   * Instagram-style diagonal gradient image, per pixel, as in the original:
   * t = ((1 - x/(w-1)) + y/(h-1)) / 2 -> top-right = first stop, bottom-left = last.
   */
  function gradImage(w, h, stops) {
    const cols = stops.map(([p, c]) => [p, hexRgb(c)]);
    const c = makeCanvas(w, h), g = ctx2d(c);
    const id = g.createImageData(w, h), d = id.data;
    for (let y = 0; y < h; y++) {
      for (let x = 0; x < w; x++) {
        const t = ((1 - x / Math.max(1, w - 1)) + y / Math.max(1, h - 1)) / 2;
        let lo = cols[0], hi = cols[cols.length - 1];
        for (let j = 0; j < cols.length - 1; j++) {
          if (cols[j][0] <= t && t <= cols[j + 1][0]) { lo = cols[j]; hi = cols[j + 1]; break; }
        }
        const k = (t - lo[0]) / Math.max(1e-6, hi[0] - lo[0]);
        const col = lerp(lo[1], hi[1], k);
        const i = (y * w + x) * 4;
        d[i] = col[0]; d[i + 1] = col[1]; d[i + 2] = col[2]; d[i + 3] = 255;
      }
    }
    g.putImageData(id, 0, 0);
    return c;
  }

  /** A w x h canvas holding the platform colour field (gradient or solid). */
  function fieldCanvas(spec, w, h) {
    if (spec.gradient) { return gradImage(w, h, spec.gradient); }
    const c = makeCanvas(w, h), g = ctx2d(c);
    g.fillStyle = rgbCss(hexRgb(spec.chip || spec.bg));
    g.fillRect(0, 0, w, h);
    return c;
  }

  /** Paint the brand mark centred-ish: box = (x, y, side). */
  function drawGlyph(g, site, box, colour) {
    const p = glyphPath(site);
    if (!p) { return; }
    const [bx, by, side] = box;
    const size = Math.max(1, Math.round(side));
    g.save();
    g.translate(Math.round(bx), Math.round(by));
    g.scale(size / GLYPH_VIEWBOX, size / GLYPH_VIEWBOX);
    g.fillStyle = rgbCss(colour);
    g.fill(p, 'evenodd');
    g.restore();
  }

  /** An app-icon chip of exactly (side, side), mark included (variants A, B). */
  function makeChip(site, side, o) {
    const spec = siteSpec(site, o);
    const c = makeCanvas(side, side), g = ctx2d(c);
    g.drawImage(fieldCanvas(spec, side, side), 0, 0);
    g.globalCompositeOperation = 'destination-in';
    polyPath(g, squirclePoints(0, 0, side, 256, CHIP_EXPONENT));
    g.fillStyle = '#000';
    g.fill();
    g.globalCompositeOperation = 'source-over';
    if (glyphPath(site)) {
      const gs = pyRound(side * 0.58);
      const off = Math.floor((side - gs) / 2);
      drawGlyph(g, site, [off, off, gs], hexRgb(spec.glyph));
    }
    return c;
  }

  /** The brand-coloured block carrying the mark, rounded only on `corners` (C, D, E). */
  function makeBrandBlock(site, w, h, rad, corners, glyphFrac, o) {
    const spec = siteSpec(site, o);
    const c = makeCanvas(w, h), g = ctx2d(c);
    g.drawImage(fieldCanvas(spec, w, h), 0, 0);
    g.globalCompositeOperation = 'destination-in';
    polyPath(g, partialRoundPoints(0, 0, w, h, rad, corners, 40));
    g.fillStyle = '#000';
    g.fill();
    g.globalCompositeOperation = 'source-over';
    if (glyphPath(site)) {
      const gs = pyRound(Math.min(w, h) * glyphFrac);
      drawGlyph(g, site, [Math.floor((w - gs) / 2), Math.floor((h - gs) / 2), gs], hexRgb(spec.glyph));
    }
    return c;
  }

  /**
   * The strap body: rounded rectangle with the locator's subtle two-tone sheen
   * (lighter top half fading to the base, darker bottom half), or flat.
   */
  function makeStrap(w, h, radius, baseRgb, sheen) {
    const c = makeCanvas(w, h), g = ctx2d(c);
    g.fillStyle = rgbCss(baseRgb);
    g.fillRect(0, 0, w, h);
    if (sheen) {
      const half = Math.floor(h / 2);
      const topHi = lerp(baseRgb, [255, 255, 255], 0.16);
      for (let y = 0; y < half; y++) {
        g.fillStyle = rgbCss(lerp(topHi, baseRgb, y / Math.max(1, half - 1)));
        g.fillRect(0, y, w, 1);
      }
      const botLo = lerp(baseRgb, [0, 0, 0], 0.10);
      for (let y = half; y < h; y++) {
        g.fillStyle = rgbCss(lerp(baseRgb, botLo, (y - half) / Math.max(1, h - half - 1)));
        g.fillRect(0, y, w, 1);
      }
    }
    g.globalCompositeOperation = 'destination-in';
    polyPath(g, partialRoundPoints(0, 0, w, h, radius, ALL_CORNERS, 40));
    g.fillStyle = '#000';
    g.fill();
    return c;
  }

  // ---- Gaussian blur as three box blurs (the same family PIL uses) ----
  function boxesForGauss(sigma, n) {
    const wIdeal = Math.sqrt(12 * sigma * sigma / n + 1);
    let wl = Math.floor(wIdeal);
    if (wl % 2 === 0) { wl--; }
    const wu = wl + 2;
    const mIdeal = (12 * sigma * sigma - n * wl * wl - 4 * n * wl - 3 * n) / (-4 * wl - 4);
    const m = Math.round(mIdeal);
    const sizes = [];
    for (let i = 0; i < n; i++) { sizes.push(i < m ? wl : wu); }
    return sizes;
  }
  function boxBlurH(src, dst, w, h, r) {
    const iarr = 1 / (r + r + 1);
    for (let i = 0; i < h; i++) {
      let ti = i * w, li = ti, ri = ti + r;
      const fv = src[ti], lv = src[ti + w - 1];
      let val = (r + 1) * fv;
      for (let j = 0; j < r; j++) { val += src[ti + j]; }
      for (let j = 0; j <= r; j++) { val += src[ri++] - fv; dst[ti++] = val * iarr; }
      for (let j = r + 1; j < w - r; j++) { val += src[ri++] - src[li++]; dst[ti++] = val * iarr; }
      for (let j = w - r; j < w; j++) { val += lv - src[li++]; dst[ti++] = val * iarr; }
    }
  }
  function boxBlurT(src, dst, w, h, r) {
    const iarr = 1 / (r + r + 1);
    for (let i = 0; i < w; i++) {
      let ti = i, li = ti, ri = ti + r * w;
      const fv = src[ti], lv = src[ti + w * (h - 1)];
      let val = (r + 1) * fv;
      for (let j = 0; j < r; j++) { val += src[ti + j * w]; }
      for (let j = 0; j <= r; j++) { val += src[ri] - fv; dst[ti] = val * iarr; ri += w; ti += w; }
      for (let j = r + 1; j < h - r; j++) { val += src[ri] - src[li]; dst[ti] = val * iarr; li += w; ri += w; ti += w; }
      for (let j = h - r; j < h; j++) { val += lv - src[li]; dst[ti] = val * iarr; li += w; ti += w; }
    }
  }
  function gaussBlur(a, w, h, sigma) {
    const tmp = new Float32Array(a.length);
    for (const size of boxesForGauss(sigma, 3)) {
      const r = (size - 1) >> 1;
      boxBlurH(a, tmp, w, h, r);
      boxBlurT(tmp, a, w, h, r);
    }
  }

  /**
   * A soft drop shadow taken from `layer`'s own alpha. As in the original
   * (PIL paste with the layer's own alpha as mask), the shadow alpha is applied
   * twice: effective alpha = a * a / 255, which is why it reads lighter than
   * the nominal "opacity".
   */
  function shadowFrom(layer, blur, drop, opacity) {
    const w = layer.width, h = layer.height;
    const src = ctx2d(layer).getImageData(0, 0, w, h).data;
    const a = new Float32Array(w * h);
    for (let i = 0; i < a.length; i++) { a[i] = Math.floor(src[i * 4 + 3] * opacity / 255); }
    gaussBlur(a, w, h, blur);
    const out = makeCanvas(w, h), g = ctx2d(out);
    const id = g.createImageData(w, h), d = id.data;
    for (let y = drop; y < h; y++) {
      const sy = y - drop;
      for (let x = 0; x < w; x++) {
        const v = Math.round(a[sy * w + x]);
        d[(y * w + x) * 4 + 3] = Math.round(v * v / 255);
      }
    }
    g.putImageData(id, 0, 0);
    return out;
  }

  // ---- text metrics (canvas stand-in for PIL font.getbbox) ----
  let measureCtx = null;
  function mctx() {
    if (!measureCtx) { measureCtx = ctx2d(makeCanvas(8, 8)); }
    return measureCtx;
  }
  function fontCss(px) { return `${FONT_WEIGHT} ${px}px ${FONT_STACK}`; }

  /** Font size whose CAPITAL height is capPx (same approach as the original). */
  function sizeForCap(capPx) {
    const m = mctx();
    m.font = fontCss(100);
    const t = m.measureText('HXNI');
    const ratio = (t.actualBoundingBoxAscent + t.actualBoundingBoxDescent) / 100 || 0.72;
    return Math.max(4, pyRound(capPx / ratio));
  }
  /** {tw, x0} : ink width and the ink's left offset from the text origin. */
  function textBox(txt, px) {
    const m = mctx();
    m.font = fontCss(px);
    const t = m.measureText(txt);
    const x0 = Math.floor(-t.actualBoundingBoxLeft);
    const x1 = Math.ceil(t.actualBoundingBoxRight);
    return { tw: x1 - x0, x0 };
  }
  function drawText(g, txt, px, x, y, colour) {
    g.font = fontCss(px);
    g.textBaseline = 'alphabetic';
    g.textAlign = 'left';
    g.fillStyle = typeof colour === 'string' ? colour : rgbCss(colour);
    g.fillText(txt, x, y);
  }

  // ------------------------------------------------------------------
  // the five variants. Each returns { canvas, pad } at SS scale.
  // ------------------------------------------------------------------
  function finish(W, HH, body, shadowBlur, shadowOpacity, o) {
    const img = makeCanvas(W, HH), g = ctx2d(img);
    if (o.shadow) { g.drawImage(shadowFrom(body, shadowBlur, 3 * SS, shadowOpacity), 0, 0); }
    g.drawImage(body, 0, 0);
    return { img, g };
  }

  function variantA(site, handle, opts) {
    const o = resolveOpts(site, opts), s = SS;
    const H = o.h * s, noChip = !!o.noChip;
    const chip = noChip ? 0 : Math.trunc(H * 1.28);
    const rad = o.radius * s;
    const after = Math.trunc(H * 0.30), trail = Math.trunc(H * 0.34);
    const txt = handleText(site, handle, o);
    const fpx = sizeForCap(o.cap * s);
    const { tw, x0 } = textBox(txt, fpx);
    const lead = noChip ? 0 : Math.trunc(chip * 0.52);
    const barW = (chip - lead) + after + tw + trail;
    const pad = Math.trunc(H * 0.5);
    const W = pad * 2 + lead + barW, HH = pad * 2 + Math.max(chip, H);
    const barY = noChip ? pad : pad + Math.floor((chip - H) / 2);
    const body = makeCanvas(W, HH), bg = ctx2d(body);
    bg.drawImage(makeStrap(barW, H, rad, hexRgb(o.bg), true), pad + lead, barY);
    if (!noChip) { bg.drawImage(makeChip(site, chip, o), pad, pad); }
    const { img, g } = finish(W, HH, body, 3.0 * s, 150, o);
    drawText(g, txt, fpx, pad + chip + after - x0, barY + Math.floor(H / 2) + Math.trunc(o.cap * s * 0.5), textRgb(o, hexRgb(o.fg)));
    return { canvas: img, pad };
  }

  function variantB(site, handle, opts) {
    const o = resolveOpts(site, opts), s = SS;
    const H = o.h * s, noChip = !!o.noChip;
    const inset = noChip ? 0 : Math.trunc(H * 0.13);
    const chip = noChip ? 0 : H - inset * 2;
    const rad = o.radius * s;
    const after = Math.trunc(H * 0.22), trail = Math.trunc(H * 0.32);
    const txt = handleText(site, handle, o);
    const fpx = sizeForCap(o.cap * s);
    const { tw, x0 } = textBox(txt, fpx);
    const barW = inset + chip + after + tw + trail;
    const pad = Math.trunc(H * 0.5);
    const W = pad * 2 + barW, HH = pad * 2 + H;
    const body = makeCanvas(W, HH), bg = ctx2d(body);
    bg.drawImage(makeStrap(barW, H, rad, hexRgb(o.bg), true), pad, pad);
    if (!noChip) { bg.drawImage(makeChip(site, chip, o), pad + inset, pad + inset); }
    const { img, g } = finish(W, HH, body, 3.0 * s, 150, o);
    drawText(g, txt, fpx, pad + inset + chip + after - x0, pad + Math.floor(H / 2) + Math.trunc(o.cap * s * 0.5), textRgb(o, hexRgb(o.fg)));
    return { canvas: img, pad };
  }

  /** Strap with the brand block merged onto its leading end (variants C, D, E). */
  function strapWithBlock(site, W, HH, pad, barY, barW, H, blk, rad, barRgb, sheen, glyphFrac, o) {
    const body = makeCanvas(W, HH), bg = ctx2d(body);
    const strap = makeStrap(barW, H, rad, barRgb, sheen);
    if (blk > 0) {
      // the block covers the strap's leading end, so only draw the strap beyond it
      bg.drawImage(strap, blk, 0, barW - blk, H, pad + blk, barY, barW - blk, H);
      bg.drawImage(makeBrandBlock(site, blk, H, rad, ['tl', 'bl'], glyphFrac, o), pad, barY);
    } else {
      bg.drawImage(strap, pad, barY);
    }
    return body;
  }

  function variantC(site, handle, opts) {
    const o = resolveOpts(site, opts), s = SS;
    const H = o.h * s, rad = o.radius * s, noChip = !!o.noChip;
    const blk = noChip ? 0 : H;
    const after = Math.trunc(H * 0.26), trail = Math.trunc(H * 0.34);
    const txt = handleText(site, handle, o);
    const fpx = sizeForCap(o.cap * s);
    const { tw, x0 } = textBox(txt, fpx);
    const barW = blk + after + tw + trail;
    const pad = Math.trunc(H * 0.5);
    const W = pad * 2 + barW, HH = pad * 2 + H;
    const body = strapWithBlock(site, W, HH, pad, pad, barW, H, blk, rad, hexRgb(o.bar), true, 0.52, o);
    const { img, g } = finish(W, HH, body, 3.0 * s, 150, o);
    drawText(g, txt, fpx, pad + blk + after - x0, pad + Math.floor(H / 2) + Math.trunc(o.cap * s * 0.5), textRgb(o, [255, 255, 255]));
    return { canvas: img, pad };
  }

  function variantD(site, handle, opts) {
    const o = resolveOpts(site, opts), s = SS;
    const H = o.h * s, rad = o.radius * s, noChip = !!o.noChip;
    const blk = noChip ? 0 : H;
    const after = Math.trunc(H * 0.26), trail = Math.trunc(H * 0.34);
    const txt = handleText(site, handle, o);
    const fpx = sizeForCap(o.cap * s);
    const { tw, x0 } = textBox(txt, fpx);
    const barW = blk + after + tw + trail;
    const pad = Math.trunc(H * 0.5);
    const W = pad * 2 + barW, HH = pad * 2 + H;
    const body = strapWithBlock(site, W, HH, pad, pad, barW, H, blk, rad, hexRgb(colourOverride(o.light) || '#F4F4F4'), false, 0.52, o);
    const { img, g } = finish(W, HH, body, 3.2 * s, 165, o);
    drawText(g, txt, fpx, pad + blk + after - x0, pad + Math.floor(H / 2) + Math.trunc(o.cap * s * 0.5), textRgb(o, [20, 20, 20]));
    return { canvas: img, pad };
  }

  function variantE(site, handle, opts) {
    const o = resolveOpts(site, opts), s = SS;
    const H = Math.trunc(o.h * 1.34) * s, rad = o.radius * s, noChip = !!o.noChip;
    const blk = noChip ? 0 : H;
    const after = Math.trunc(H * 0.24), trail = Math.trunc(H * 0.30);
    const txt = handleText(site, handle, o);
    const kick = o.kicker == null ? 'CREDIT' : String(o.kicker).toUpperCase();   // empty = no label line
    const fMain = sizeForCap(o.cap * s);
    const fKick = sizeForCap(o.cap * 0.62 * s);
    const main = textBox(txt, fMain);
    const kb = textBox(kick, fKick);
    const barW = blk + after + Math.max(main.tw, kb.tw) + trail;
    const pad = Math.trunc(H * 0.4);
    const W = pad * 2 + barW, HH = pad * 2 + H;
    const body = strapWithBlock(site, W, HH, pad, pad, barW, H, blk, rad, hexRgb(o.bar), true, 0.50, o);
    const { img, g } = finish(W, HH, body, 3.0 * s, 150, o);
    const spec = siteSpec(site, o);
    // Converter v1.3.20.31: brand colour lightened until the kicker reaches 8:1 contrast on the bar;
    // a Custom colour is used exactly as chosen.
    const kickBase = spec.locked ? hexRgb('#D8D8D8') : hexRgb(spec.bg);
    const kickCol = site === 'custom' ? kickBase : kickerColour(kickBase, hexRgb(o.bar));
    const tx = pad + blk + after;
    const mainCol = textRgb(o, [255, 255, 255]);
    if (kick) {
      drawText(g, kick, fKick, tx - kb.x0, pad + Math.trunc(H * 0.40), kickCol);
      drawText(g, txt, fMain, tx - main.x0, pad + Math.trunc(H * 0.83), mainCol);
    } else {
      drawText(g, txt, fMain, tx - main.x0, pad + Math.floor(H / 2) + Math.trunc(o.cap * s * 0.5), mainCol);
    }
    return { canvas: img, pad };
  }

  const VARIANTS = {
    A: ['Proud chip', variantA],
    B: ['Inset chip', variantB],
    C: ['Dark bar', variantC],
    D: ['Light bar', variantD],
    E: ['Kicker 2-line', variantE],
  };

  // ------------------------------------------------------------------
  // Lanczos-3 downscale of the supersampled tab (premultiplied, like PIL)
  // ------------------------------------------------------------------
  function lanczosKernel(x) {
    if (x === 0) { return 1; }
    if (x <= -3 || x >= 3) { return 0; }
    const px = Math.PI * x;
    return 3 * Math.sin(px) * Math.sin(px / 3) / (px * px);
  }
  function axisCoeffs(inSize, outSize) {
    const scale = inSize / outSize, fscale = Math.max(scale, 1), support = 3 * fscale;
    const out = [];
    for (let xx = 0; xx < outSize; xx++) {
      const center = (xx + 0.5) * scale;
      const xmin = Math.max(0, Math.floor(center - support + 0.5));
      const xmax = Math.min(inSize, Math.floor(center + support + 0.5));
      const ww = [];
      let sum = 0;
      for (let x = xmin; x < xmax; x++) {
        const wv = lanczosKernel((x - center + 0.5) / fscale);
        ww.push(wv); sum += wv;
      }
      for (let i = 0; i < ww.length; i++) { ww[i] /= (sum || 1); }
      out.push({ xmin, ww });
    }
    return out;
  }
  function downscale(canvas, dw, dh) {
    const sw = canvas.width, sh = canvas.height;
    const src = ctx2d(canvas).getImageData(0, 0, sw, sh).data;
    const pm = new Float32Array(sw * sh * 4);          // premultiplied
    for (let i = 0; i < sw * sh; i++) {
      const a = src[i * 4 + 3] / 255;
      pm[i * 4] = src[i * 4] * a; pm[i * 4 + 1] = src[i * 4 + 1] * a;
      pm[i * 4 + 2] = src[i * 4 + 2] * a; pm[i * 4 + 3] = src[i * 4 + 3];
    }
    const cx = axisCoeffs(sw, dw), cy = axisCoeffs(sh, dh);
    const mid = new Float32Array(dw * sh * 4);
    for (let y = 0; y < sh; y++) {
      for (let x = 0; x < dw; x++) {
        const { xmin, ww } = cx[x];
        let r = 0, g = 0, b = 0, a = 0;
        for (let k = 0; k < ww.length; k++) {
          const i = (y * sw + xmin + k) * 4, wv = ww[k];
          r += pm[i] * wv; g += pm[i + 1] * wv; b += pm[i + 2] * wv; a += pm[i + 3] * wv;
        }
        const o = (y * dw + x) * 4;
        mid[o] = r; mid[o + 1] = g; mid[o + 2] = b; mid[o + 3] = a;
      }
    }
    const out = new Uint8ClampedArray(dw * dh * 4);
    for (let y = 0; y < dh; y++) {
      const { xmin, ww } = cy[y];
      for (let x = 0; x < dw; x++) {
        let r = 0, g = 0, b = 0, a = 0;
        for (let k = 0; k < ww.length; k++) {
          const i = ((xmin + k) * dw + x) * 4, wv = ww[k];
          r += mid[i] * wv; g += mid[i + 1] * wv; b += mid[i + 2] * wv; a += mid[i + 3] * wv;
        }
        a = Math.max(0, Math.min(255, a));
        const o = (y * dw + x) * 4, inv = a > 0 ? 255 / a : 0;
        out[o] = Math.round(r * inv); out[o + 1] = Math.round(g * inv);
        out[o + 2] = Math.round(b * inv); out[o + 3] = Math.round(a);
      }
    }
    return new ImageData(out, dw, dh);
  }

  // ------------------------------------------------------------------
  // composing the frame
  // ------------------------------------------------------------------
  /**
   * One full 1920x1080 transparent frame with the credit in the chosen top
   * corner. opts: { site, variant, position:'tl'|'tr', custom:{bg} }.
   * Returns { canvas, bbox:{x,y,w,h} } or null for an empty credit.
   */
  function render(handle, opts) {
    opts = opts || {};
    handle = String(handle == null ? '' : handle).trim();
    if (!handle) { return null; }
    const site = SITES[opts.site] ? opts.site : 'custom';
    const variant = VARIANTS[opts.variant] ? opts.variant : 'C';
    const position = ['tl', 'tr', 'bl', 'br'].indexOf(opts.position) >= 0 ? opts.position : 'tr';
    const left = position[1] === 'l', bottom = position[0] === 'b';
    const margin = (v, dflt) => (v === '' || v == null || !isFinite(+v)) ? dflt : Math.max(0, Math.min(600, +v));
    const ex = margin(opts.edgeX, EDGE_X), ey = margin(opts.edgeY, TOP_Y);
    const o = Object.assign({}, opts, { right: !left });
    const big = VARIANTS[variant][1](site, handle, o);
    const tw = Math.max(1, Math.floor(big.canvas.width / SS));
    const th = Math.max(1, Math.floor(big.canvas.height / SS));
    const tab = downscale(big.canvas, tw, th);
    const inset = Math.floor(big.pad / SS);
    const x = left ? (ex - inset) : (FRAME_W - ex - tw + inset);
    const y = bottom ? (FRAME_H - ey - th + inset) : (ey - inset);
    const frame = makeCanvas(FRAME_W, FRAME_H);
    ctx2d(frame).putImageData(tab, x, y);
    return { canvas: frame, bbox: { x, y, w: tw, h: th } };
  }

  /**
   * FILL + MATTE from one frame (so the pair cannot misalign).
   *  fill  = the frame itself, RGBA on transparent
   *  matte = the frame's alpha as white-on-black, opaque RGB (as the original)
   *  fillOverBlack = the original's FILL form (frame composited over black)
   */
  function fillMatte(frameCanvas) {
    const g = ctx2d(frameCanvas);
    const src = g.getImageData(0, 0, FRAME_W, FRAME_H);
    const matte = makeCanvas(FRAME_W, FRAME_H), mg = ctx2d(matte);
    const md = mg.createImageData(FRAME_W, FRAME_H);
    for (let i = 0; i < FRAME_W * FRAME_H; i++) {
      const a = src.data[i * 4 + 3];
      md.data[i * 4] = a; md.data[i * 4 + 1] = a; md.data[i * 4 + 2] = a; md.data[i * 4 + 3] = 255;
    }
    mg.putImageData(md, 0, 0);
    const black = makeCanvas(FRAME_W, FRAME_H), bg = ctx2d(black);
    bg.fillStyle = '#000'; bg.fillRect(0, 0, FRAME_W, FRAME_H);
    bg.drawImage(frameCanvas, 0, 0);
    return { fill: frameCanvas, matte, fillOverBlack: black };
  }

  // ------------------------------------------------------------------
  // offline link parser (no network, ever)
  // ------------------------------------------------------------------
  function emptyResult() {
    return { platform: null, handle: null, kind: 'unknown', id: null, needsLookup: false, handleKind: null };
  }
  function res(platform, extra) { return Object.assign(emptyResult(), { platform }, extra || {}); }

  const BARE_AT = /^\s*@(\S+)\s*$/;
  const BARE_R = /^\s*r\/(\S+)\s*$/;
  const BARE_U = /^\s*u\/(\S+)\s*$/;
  function tryBare(s) {
    let m = BARE_AT.exec(s);
    if (m) { return Object.assign(emptyResult(), { handle: m[1].replace(/^@+/, ''), kind: 'profile' }); }
    m = BARE_R.exec(s);
    if (m) { return res('reddit', { handle: m[1], handleKind: 'subreddit', kind: 'profile' }); }
    m = BARE_U.exec(s);
    if (m) { return res('reddit', { handle: m[1], handleKind: 'user', kind: 'profile' }); }
    return null;
  }

  const X_HOSTS = new Set(['twitter.com', 'x.com', 'mobile.twitter.com', 'mobile.x.com', 't.co']);
  const X_RESERVED = new Set(['i', 'home', 'explore', 'notifications', 'messages', 'search', 'settings',
    'logout', 'login', 'intent', 'hashtag', 'compose']);
  function parseX(host, qs, parts) {
    const r = res('x');
    if (host === 't.co') { r.kind = 'post'; r.needsLookup = true; if (parts.length) { r.id = parts[0]; } return r; }
    if (parts.length >= 3 && parts[0] === 'i' && parts[1] === 'web' && parts[2] === 'status') {
      r.kind = 'post'; r.needsLookup = true; r.id = parts.length > 3 ? parts[3] : null; return r;
    }
    if (parts.length >= 3 && parts[1] === 'status') {
      if (!X_RESERVED.has(parts[0].toLowerCase())) {
        r.handle = parts[0]; r.kind = 'post'; r.id = parts[2]; return r;
      }
    }
    if (parts.length === 1 && !X_RESERVED.has(parts[0].toLowerCase())) {
      r.handle = parts[0]; r.kind = 'profile'; return r;
    }
    r.kind = 'unknown';
    return r;
  }

  const REDDIT_HOSTS = new Set(['reddit.com', 'www.reddit.com', 'old.reddit.com', 'np.reddit.com', 'redd.it']);
  function parseReddit(host, qs, parts) {
    const r = res('reddit');
    if (host === 'redd.it') {
      r.kind = 'post'; r.needsLookup = true; r.id = parts.length ? parts[0] : null; r.handleKind = 'subreddit'; return r;
    }
    if (parts.length && (parts[0] === 'user' || parts[0] === 'u') && parts.length >= 2) {
      r.handle = parts[1]; r.handleKind = 'user'; r.kind = 'profile'; return r;
    }
    if (parts.length && parts[0] === 'r' && parts.length >= 2) {
      r.handle = parts[1]; r.handleKind = 'subreddit';
      if (parts.length >= 4 && parts[2] === 'comments') { r.id = parts[3]; r.kind = 'post'; return r; }
      if (parts.length >= 4 && parts[2] === 's') { r.id = parts[3]; r.kind = 'post'; r.needsLookup = true; return r; }
      r.kind = 'profile';
      return r;
    }
    r.kind = 'unknown'; r.handleKind = 'subreddit';
    return r;
  }

  const IG_HOSTS = new Set(['instagram.com', 'www.instagram.com', 'm.instagram.com', 'instagr.am', 'www.instagr.am']);
  const IG_RESERVED = new Set(['p', 'reel', 'reels', 'tv', 'stories', 'explore', 'accounts', 's', 'direct',
    'ar', 'about', 'developer', 'legal', 'press', 'brands', 'creators', 'directory', 'email', 'login',
    'register', 'terms', 'privacy', 'help', 'challenge']);
  function parseInstagram(host, qs, parts) {
    const r = res('instagram');
    if (!parts.length) { r.kind = 'profile'; r.needsLookup = true; return r; }
    const seg0 = parts[0].toLowerCase();
    if (seg0 === 'p' && parts.length >= 2) { r.id = parts[1]; r.kind = 'post'; r.needsLookup = true; return r; }
    if ((seg0 === 'reel' || seg0 === 'reels') && parts.length >= 2) { r.id = parts[1]; r.kind = 'reel'; r.needsLookup = true; return r; }
    if (seg0 === 'tv' && parts.length >= 2) { r.id = parts[1]; r.kind = 'video'; r.needsLookup = true; return r; }
    if (seg0 === 'stories' && parts.length >= 2) { r.handle = parts[1]; r.kind = 'story'; r.id = parts.length >= 3 ? parts[2] : null; return r; }
    if (seg0 === 's' && parts.length >= 2) { r.id = parts[1]; r.kind = 'post'; r.needsLookup = true; return r; }
    if (!IG_RESERVED.has(seg0)) { r.handle = parts[0]; r.kind = 'profile'; return r; }
    r.kind = 'unknown';
    return r;
  }

  const FB_HOSTS = new Set(['facebook.com', 'www.facebook.com', 'm.facebook.com', 'fb.watch', 'fb.com', 'www.fb.com']);
  const FB_RESERVED = new Set(['watch', 'reel', 'reels', 'share', 'video.php', 'photo.php', 'permalink.php',
    'profile.php', 'people', 'groups', 'events', 'pages', 'story.php', 'gaming', 'pg', 'login', 'dialog',
    'sharer', 'ajax', 'plugins', 'notes', 'l', 'n', 'i', 'hashtag', 'search', 'stories', 'bookmarks', 'saved',
    'me', 'notifications', 'settings', 'help', 'terms', 'privacy', 'about', 'marketplace', 'jobs', 'videos']);
  function parseFacebook(host, qs, parts) {
    const r = res('facebook');
    const q = (k) => (qs.get(k) == null ? null : qs.get(k));
    if (host === 'fb.watch') { r.kind = 'video'; r.needsLookup = true; r.id = parts.length ? parts[0] : null; return r; }
    const seg0 = parts.length ? parts[0].toLowerCase() : '';
    if (seg0 === 'watch') { r.kind = 'video'; r.needsLookup = true; r.id = q('v'); return r; }
    if ((seg0 === 'reel' || seg0 === 'reels') && parts.length >= 2) { r.kind = 'reel'; r.needsLookup = true; r.id = parts[1]; return r; }
    if (seg0 === 'video.php') { r.kind = 'video'; r.needsLookup = true; r.id = q('v'); return r; }
    if (seg0 === 'photo.php') { r.kind = 'post'; r.needsLookup = true; r.id = q('fbid'); return r; }
    if (seg0 === 'permalink.php') { r.kind = 'post'; r.needsLookup = true; r.id = q('story_fbid'); return r; }
    if (seg0 === 'profile.php') { r.kind = 'profile'; r.needsLookup = true; r.id = q('id'); return r; }
    if (seg0 === 'share' && parts.length >= 3 && ['v', 'r', 'p'].indexOf(parts[1].toLowerCase()) >= 0) {
      r.kind = { v: 'video', r: 'reel', p: 'post' }[parts[1].toLowerCase()] || 'post';
      r.needsLookup = true; r.id = parts[2]; return r;
    }
    if (seg0 === 'people' && parts.length >= 3) { r.handle = parts[1]; r.kind = 'profile'; r.id = parts[2]; return r; }
    if (parts.length >= 3 && parts[1].toLowerCase() === 'videos' && !FB_RESERVED.has(seg0)) {
      r.handle = parts[0]; r.kind = 'video'; r.id = parts[2]; return r;
    }
    if (parts.length >= 3 && parts[1].toLowerCase() === 'posts' && !FB_RESERVED.has(seg0)) {
      r.handle = parts[0]; r.kind = 'post'; r.id = parts[2]; return r;
    }
    if (parts.length >= 3 && parts[1].toLowerCase() === 'activity' && !FB_RESERVED.has(seg0)) {
      r.handle = parts[0]; r.kind = 'post'; r.id = parts[2]; return r;
    }
    if (parts.length === 1 && !FB_RESERVED.has(seg0)) { r.handle = parts[0]; r.kind = 'profile'; return r; }
    r.kind = 'unknown'; r.needsLookup = true;
    return r;
  }

  const YT_HOSTS = new Set(['youtube.com', 'www.youtube.com', 'm.youtube.com', 'youtu.be', 'www.youtu.be']);
  function parseYouTube(host, qs, parts) {
    const r = res('youtube');
    if (host === 'youtu.be' || host === 'www.youtu.be') {
      r.kind = 'video'; r.needsLookup = true; r.id = parts.length ? parts[0] : null; return r;
    }
    const seg0 = parts.length ? parts[0].toLowerCase() : '';
    if (seg0 === 'watch') { r.kind = 'video'; r.needsLookup = true; r.id = qs.get('v'); return r; }
    if (seg0 === 'shorts' && parts.length >= 2) { r.kind = 'short'; r.needsLookup = true; r.id = parts[1]; return r; }
    if (['live', 'embed', 'v'].indexOf(seg0) >= 0 && parts.length >= 2) {
      r.kind = 'video'; r.needsLookup = true; r.id = parts[1]; return r;
    }
    if (seg0.charAt(0) === '@' && seg0.length > 1) { r.handle = parts[0].slice(1); r.kind = 'profile'; return r; }
    if (seg0 === 'channel' && parts.length >= 2) { r.handle = parts[1]; r.kind = 'profile'; r.needsLookup = true; return r; }
    if ((seg0 === 'c' || seg0 === 'user') && parts.length >= 2) { r.handle = parts[1]; r.kind = 'profile'; return r; }
    r.kind = 'unknown';
    return r;
  }

  const TT_HOSTS = new Set(['tiktok.com', 'www.tiktok.com', 'm.tiktok.com', 'vm.tiktok.com', 'vt.tiktok.com']);
  function parseTikTok(host, qs, parts) {
    const r = res('tiktok');
    if (host === 'vm.tiktok.com' || host === 'vt.tiktok.com') {
      r.kind = 'video'; r.needsLookup = true; r.id = parts.length ? parts[0] : null; return r;
    }
    const seg0 = parts.length ? parts[0] : '';
    if (seg0.toLowerCase() === 't' && parts.length >= 2) { r.kind = 'video'; r.needsLookup = true; r.id = parts[1]; return r; }
    if (seg0.charAt(0) === '@' && parts.length >= 3 && parts[1].toLowerCase() === 'video') {
      r.handle = seg0.slice(1); r.kind = 'video'; r.id = parts[2]; return r;
    }
    if (seg0.charAt(0) === '@' && seg0.length > 1) { r.handle = seg0.slice(1); r.kind = 'profile'; return r; }
    r.kind = 'unknown';
    return r;
  }

  const DISPATCH = [
    [X_HOSTS, parseX], [REDDIT_HOSTS, parseReddit], [IG_HOSTS, parseInstagram],
    [FB_HOSTS, parseFacebook], [YT_HOSTS, parseYouTube], [TT_HOSTS, parseTikTok],
  ];

  function safeDecode(s) { try { return decodeURIComponent(s); } catch (e) { return s; } }

  /**
   * Link or bare handle -> { platform, handle, kind, id, needsLookup, handleKind }.
   * Never throws. platform is null for anything unrecognised. A link that
   * identifies the platform but not the poster has handle = null and
   * needsLookup = true: the original asks yt-dlp there; this port never does.
   */
  function parseLink(input) {
    try {
      const str = String(input == null ? '' : input).trim();
      if (!str) { return emptyResult(); }
      const bare = tryBare(str);
      if (bare) { return bare; }
      let norm = str;
      if (!/^[a-zA-Z][a-zA-Z0-9+\-.]*:\/\//.test(norm)) { norm = 'https://' + norm; }
      let u;
      try { u = new URL(norm); } catch (e) { return emptyResult(); }
      const host = u.hostname.toLowerCase();
      let fn = null;
      for (const [hosts, f] of DISPATCH) { if (hosts.has(host)) { fn = f; break; } }
      if (!fn) { return emptyResult(); }
      const parts = u.pathname.split('/').filter(Boolean).map(safeDecode);
      return fn(host, u.searchParams, parts);
    } catch (e) {
      return emptyResult();
    }
  }

  /**
   * What the UI should do with parseLink's answer.
   * -> { site, handle, note } ; site/handle are null when nothing was learned.
   */
  function interpretLink(input) {
    const info = parseLink(input);
    const isBare = /^\s*(@|r\/|u\/)/.test(String(input || ''));
    if (!info.platform && !(isBare && info.handle)) {
      return { site: null, handle: null, kind: null,
        note: 'That was not recognised as a link from one of the six platforms. Set the platform and the credit by hand.' };
    }
    if (!info.platform) {   // bare @name: platform unknown, keep the current selection
      return { site: null, handle: info.handle, kind: 'profile',
        note: `Read the name "${info.handle}". Choose the platform yourself.` };
    }
    const label = SITE_LABELS[info.platform] || info.platform;
    let handle = info.handle;
    // Converter v1.3.20.31 poster_name(): a purely numeric id is not a usable name.
    if (handle != null) { handle = String(handle).trim().replace(/^@+/, '').trim(); }
    if (handle && /^[0-9]+$/.test(handle)) { handle = ''; }
    // The Converter ignores a handle on a link flagged needs-lookup (e.g. a raw YouTube /channel/UC... id)
    // and asks the downloader's metadata instead; this page cannot look anything up, so leave the name blank.
    // Deliberate exception: a Reddit post link keeps its subreddit (the Converter would look up the poster
    // via metadata); the note below tells the user the community was used.
    if (handle && info.needsLookup && info.platform !== 'reddit') { handle = ''; }
    if (!handle) {
      return { site: info.platform, handle: null, kind: info.kind,
        note: `That is ${/^[AEIOUX]/.test(label) ? 'an' : 'a'} ${label} link, but this kind of link does not name the poster. ` +
              'Type the username into the Credit box (nothing is looked up online by this page).' };
    }
    let extra = '';
    if (info.platform === 'reddit') {
      if (info.handleKind === 'user') { handle = 'u/' + handle; }
      else if (info.handleKind === 'subreddit') {
        extra = ' The community is credited rather than the poster; change it if you want the poster.';
      }
    }
    return { site: info.platform, handle, kind: info.kind,
      note: `Read ${label} ${info.kind || 'link'} from the link: ${handle}.${extra}` };
  }

  global.Credit = {
    FRAME_W, FRAME_H, SS, EDGE_X, TOP_Y, FONT_STACK,
    SITES, SITE_ORDER, SITE_LABELS, VARIANT_LABELS, VARIANTS, GLYPH_PATHS,
    parseLink, interpretLink, handleText, render, fillMatte,
  };
})(typeof window !== 'undefined' ? window : globalThis);
