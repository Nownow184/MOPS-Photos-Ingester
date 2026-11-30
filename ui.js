/* UI wiring for the static Credit tab. All work is local; no network requests. */
(function () {
  'use strict';
  const C = window.Credit;
  const $ = (id) => document.getElementById(id);

  const elLink = $('c-link'), elLinkNote = $('c-link-note'), elSite = $('c-site'), elHandle = $('c-handle');
  const elVariant = $('c-variant'), elCustomRow = $('c-custom-row'), elCustomBg = $('c-custom-bg');
  const elPreview = $('c-preview'), elClose = $('c-close'), elNote = $('c-note');
  const elPng = $('dl-png'), elBg = $('p-bg'), elShowMatte = $('p-matte');
  const stages = [$('stage'), $('stage2')];
  const defaultLinkNote = elLinkNote.textContent;

  for (const id of C.SITE_ORDER) {
    const o = document.createElement('option');
    o.value = id; o.textContent = C.SITE_LABELS[id];
    elSite.appendChild(o);
  }
  for (const id of Object.keys(C.VARIANT_LABELS)) {
    const o = document.createElement('option');
    o.value = id; o.textContent = C.VARIANT_LABELS[id];
    if (id === 'C') { o.selected = true; }
    elVariant.appendChild(o);
  }

  function position() {
    const r = document.querySelector('input[name="c-pos"]:checked');
    return r ? r.value : 'tr';
  }
  // ---- customise controls (every default reproduces the original look) ----
  const elPrefixMode = $('c-prefix-mode'), elPrefixText = $('c-prefix-text'), elPrefixWrap = $('c-prefix-text-wrap');
  const elUpper = $('c-upper'), elKicker = $('c-kicker'), elKickerWrap = $('c-kicker-wrap');
  const elIcon = $('c-icon'), elShadow = $('c-shadow');
  const elCap = $('c-cap'), elH = $('c-h'), elRadius = $('c-radius');
  const elBrand = $('c-brand'), elBar = $('c-bar'), elText = $('c-text');
  const elEdgeX = $('c-edgex'), elEdgeY = $('c-edgey');
  const touched = { brand: false, bar: false, text: false };

  function num(el, lo, hi, dflt) {
    const v = parseFloat(el.value);
    return isFinite(v) ? Math.max(lo, Math.min(hi, v)) : dflt;
  }
  function siteIsLocked() { return !!(C.SITES[elSite.value] && C.SITES[elSite.value].locked); }

  /** Swatches show the colour the current style would use until the user changes them. */
  function syncDefaults() {
    const site = elSite.value, v = elVariant.value, spec = C.SITES[site] || C.SITES.custom;
    const siteBg = site === 'custom' ? elCustomBg.value : spec.bg;
    if (!touched.brand) { elBrand.value = siteBg.toLowerCase(); }
    const brandNow = touched.brand ? elBrand.value : siteBg;
    if (!touched.bar) { elBar.value = (v === 'A' || v === 'B' ? brandNow : v === 'D' ? '#F4F4F4' : '#111111').toLowerCase(); }
    if (!touched.text) { elText.value = (v === 'A' || v === 'B' ? spec.fg : v === 'D' ? '#141414' : '#FFFFFF').toLowerCase(); }
    elBrand.disabled = siteIsLocked() || site === 'custom';
    elIcon.disabled = site === 'custom';
    if (site === 'custom') { elIcon.checked = false; }
    elKicker.disabled = v !== 'E';
    elKickerWrap.style.opacity = v === 'E' ? '' : '0.5';
    elPrefixWrap.hidden = elPrefixMode.value !== 'text';
  }

  function currentOpts() {
    const site = elSite.value, v = elVariant.value;
    const opts = { site, variant: v, position: position(), kicker: elKicker.value, upper: elUpper.checked };
    if (site === 'custom') { opts.custom = { bg: elCustomBg.value.toUpperCase() }; }
    const mode = elPrefixMode.value;
    if (mode === 'none') { opts.prefixMode = 'none'; }
    else if (mode !== 'auto') { opts.prefixMode = 'text'; opts.prefixText = mode === 'text' ? elPrefixText.value : mode; }
    if (site !== 'custom' && !elIcon.checked) { opts.noChip = true; }
    if (!elShadow.checked) { opts.shadow = false; }
    opts.cap = num(elCap, 14, 60, 26); opts.h = num(elH, 40, 140, 64); opts.radius = num(elRadius, 0, 40, 10);
    if (touched.brand && !elBrand.disabled) { opts.brandBg = elBrand.value.toUpperCase(); }
    if (touched.bar) {
      if (v === 'A' || v === 'B') { opts.bg = elBar.value.toUpperCase(); }
      else if (v === 'D') { opts.light = elBar.value.toUpperCase(); }
      else { opts.bar = elBar.value.toUpperCase(); }
    }
    if (touched.text) { opts.textColour = elText.value.toUpperCase(); }
    opts.edgeX = num(elEdgeX, 0, 600, 112); opts.edgeY = num(elEdgeY, 0, 600, 117);
    return opts;
  }

  function resetAll() {
    touched.brand = touched.bar = touched.text = false;
    elPrefixMode.value = 'auto'; elPrefixText.value = ''; elUpper.checked = false;
    elKicker.value = 'CREDIT'; elIcon.checked = true; elShadow.checked = true;
    elCap.value = 26; elH.value = 64; elRadius.value = 10; elEdgeX.value = 112; elEdgeY.value = 117;
    document.querySelector('input[name="c-pos"][value="tr"]').checked = true;
    syncDefaults(); schedule();
  }

  let last = null;    // { frame, matte, bbox, handle, opts }

  function applySite() { elCustomRow.hidden = elSite.value !== 'custom'; syncDefaults(); }

  function showClose(srcCanvas, bbox) {
    const pad = 12;
    const x = Math.max(0, bbox.x - pad), y = Math.max(0, bbox.y - pad);
    const w = Math.min(C.FRAME_W - x, bbox.w + pad * 2), h = Math.min(C.FRAME_H - y, bbox.h + pad * 2);
    elClose.width = w; elClose.height = h;
    const g = elClose.getContext('2d');
    g.clearRect(0, 0, w, h);
    g.drawImage(srcCanvas, x, y, w, h, 0, 0, w, h);
  }

  function refresh() {
    const handle = elHandle.value;
    const g = elPreview.getContext('2d');
    g.clearRect(0, 0, C.FRAME_W, C.FRAME_H);
    if (!handle.trim()) {
      last = null;
      if (window.__creditUi && window.__creditUi.onChange) { window.__creditUi.onChange(false); }
      elPng.disabled = true;
      elClose.width = 10; elClose.height = 10;
      elNote.textContent = 'Enter a credit, or paste a link and press Read.';
      return;
    }
    try {
      const r = C.render(handle, currentOpts());
      const fm = C.fillMatte(r.canvas);
      last = { frame: fm.fill, matte: fm.matte, bbox: r.bbox, handle, opts: currentOpts() };
      const show = elShowMatte.checked ? fm.matte : fm.fill;
      g.drawImage(show, 0, 0);
      showClose(show, r.bbox);
      elPng.disabled = false;
      elNote.textContent = '';
      if (window.__creditUi && window.__creditUi.onChange) { window.__creditUi.onChange(true); }
    } catch (err) {
      last = null;
      if (window.__creditUi && window.__creditUi.onChange) { window.__creditUi.onChange(false); }
      elPng.disabled = true;
      elNote.textContent = 'Render error: ' + (err && err.message ? err.message : err);
    }
  }

  let timer = null;
  function schedule() { clearTimeout(timer); timer = setTimeout(refresh, 60); }

  function readLink() {
    const text = elLink.value.trim();
    if (!text) { elLinkNote.textContent = 'Paste a link or type a name first.'; return; }
    const r = C.interpretLink(text);
    elLinkNote.textContent = r.note;
    if (r.site) { elSite.value = r.site; applySite(); }
    if (r.handle) { elHandle.value = r.handle; }
    schedule();
  }

  // File name = the same scheme as the MXF pair: PREFIX TITLE CREDIT (upper-case), PNG only gets the extension.
  function stem() {
    const val = (r) => { const el = document.querySelector('#credit-out [data-r="' + r + '"]'); return el ? el.value : ''; };
    const prefix = String(val('prefix')).replace(/[^\p{L}\p{N}_\s-]/gu, '').toUpperCase().trim();
    const title = (String(val('title') || last.handle).trim().toUpperCase().replace(/[^A-Za-z0-9 _-]+/g, '').slice(0, 40).trim()) || 'CREDIT';
    return [prefix, title, 'CREDIT'].filter(Boolean).join(' ');
  }
  function download(canvas, name) {
    canvas.toBlob((blob) => {
      const a = document.createElement('a');
      const url = URL.createObjectURL(blob);
      a.href = url; a.download = name;
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 2000);
    }, 'image/png');
  }

  elLink.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); readLink(); } });
  elLink.addEventListener('paste', () => setTimeout(readLink, 0));
  $('c-read-link').addEventListener('click', readLink);
  elHandle.addEventListener('input', schedule);
  elVariant.addEventListener('change', () => { syncDefaults(); schedule(); });
  elCustomBg.addEventListener('input', () => { syncDefaults(); schedule(); });
  for (const el of [elPrefixMode, elPrefixText, elUpper, elKicker, elIcon, elShadow, elCap, elH, elRadius, elEdgeX, elEdgeY]) {
    el.addEventListener('input', () => { syncDefaults(); schedule(); });
    el.addEventListener('change', () => { syncDefaults(); schedule(); });
  }
  for (const [el, key, btn] of [[elBrand, 'brand', 'c-brand-reset'], [elBar, 'bar', 'c-bar-reset'], [elText, 'text', 'c-text-reset']]) {
    el.addEventListener('input', () => { touched[key] = true; syncDefaults(); schedule(); });
    $(btn).addEventListener('click', () => { touched[key] = false; syncDefaults(); schedule(); });
  }
  $('c-reset-all').addEventListener('click', resetAll);
  elSite.addEventListener('change', () => { applySite(); schedule(); });
  for (const r of document.querySelectorAll('input[name="c-pos"]')) { r.addEventListener('change', schedule); }
  elShowMatte.addEventListener('change', schedule);
  // PNG = the transparent FILL only (one RGBA file, no matte PNG)
  elPng.addEventListener('click', () => { if (last) { download(last.frame, stem() + '.png'); } });
  elBg.addEventListener('change', () => {
    for (const st of stages) {
      st.classList.remove('checker', 'bg-black', 'bg-grey', 'bg-white');
      if (elBg.value === 'checker') { st.classList.add('checker'); } else { st.classList.add('bg-' + elBg.value); }
    }
  });

  // Optional presets from the address bar, e.g. index.html?site=youtube&credit=nasa&style=C&corner=tl
  const q = new URLSearchParams(location.search);
  if (C.SITES[q.get('site')]) { elSite.value = q.get('site'); }
  if (q.get('credit')) { elHandle.value = q.get('credit').slice(0, 80); }
  if (C.VARIANT_LABELS[q.get('style')]) { elVariant.value = q.get('style'); }
  if (['tl', 'tr', 'bl', 'br'].indexOf(q.get('corner')) >= 0) {
    document.querySelector('input[name="c-pos"][value="' + q.get('corner') + '"]').checked = true;
  }
  if (q.get('link')) { elLink.value = q.get('link'); readLink(); }

  applySite();
  refresh();
  window.__creditUi = { refresh, elSite, elHandle, elVariant, elLink, readLink, getLast: () => last, onChange: null };
})();
