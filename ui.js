/* UI wiring for the static Credit page. All work is local; no network requests. */
(function () {
  'use strict';
  const C = window.Credit;
  const $ = (id) => document.getElementById(id);

  const elLink = $('c-link'), elLinkNote = $('c-link-note'), elSite = $('c-site'), elHandle = $('c-handle');
  const elVariant = $('c-variant'), elCustomRow = $('c-custom-row'), elCustomBg = $('c-custom-bg');
  const elPreview = $('c-preview'), elClose = $('c-close'), elNote = $('c-note');
  const elFill = $('dl-fill'), elMatte = $('dl-matte'), elBg = $('p-bg'), elShowMatte = $('p-matte');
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
  function currentOpts() {
    const opts = { site: elSite.value, variant: elVariant.value, position: position(), kicker: 'CREDIT' };
    if (elSite.value === 'custom') { opts.custom = { bg: elCustomBg.value.toUpperCase() }; }
    return opts;
  }

  let last = null;    // { frame, matte, bbox, handle, opts }

  function applySite() { elCustomRow.hidden = elSite.value !== 'custom'; }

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
      elFill.disabled = elMatte.disabled = true;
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
      elFill.disabled = elMatte.disabled = false;
      elNote.textContent = '';
    } catch (err) {
      last = null;
      elFill.disabled = elMatte.disabled = true;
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

  function stem() {
    const clean = (s) => String(s).replace(/[^\w.-]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 40) || 'credit';
    return `credit_${last.opts.site}_${clean(last.handle)}_${last.opts.variant}_${last.opts.position}`;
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
  elVariant.addEventListener('change', schedule);
  elCustomBg.addEventListener('input', schedule);
  elSite.addEventListener('change', () => { applySite(); schedule(); });
  for (const r of document.querySelectorAll('input[name="c-pos"]')) { r.addEventListener('change', schedule); }
  elShowMatte.addEventListener('change', schedule);
  elFill.addEventListener('click', () => { if (last) { download(last.frame, stem() + '_FILL.png'); } });
  elMatte.addEventListener('click', () => { if (last) { download(last.matte, stem() + '_MATTE.png'); } });
  elBg.addEventListener('change', () => {
    for (const st of stages) {
      st.classList.remove('checker', 'bg-black', 'bg-grey', 'bg-white');
      if (elBg.value === 'checker') { st.classList.add('checker'); } else { st.classList.add('bg-' + elBg.value); }
    }
  });

  $('font-note').textContent =
    'Typeface: generic bold system font (' + C.FONT_STACK.split(',')[0].replace(/"/g, '') +
    ' or the next one available). The original uses a licensed house face that is not included, so text widths and letter shapes differ from the on-air original.';

  // Optional presets from the address bar, e.g. index.html?site=youtube&credit=nasa&style=C&corner=tl
  const q = new URLSearchParams(location.search);
  if (C.SITES[q.get('site')]) { elSite.value = q.get('site'); }
  if (q.get('credit')) { elHandle.value = q.get('credit').slice(0, 80); }
  if (C.VARIANT_LABELS[q.get('style')]) { elVariant.value = q.get('style'); }
  if (q.get('corner') === 'tl' || q.get('corner') === 'tr') {
    document.querySelector('input[name="c-pos"][value="' + q.get('corner') + '"]').checked = true;
  }
  if (q.get('link')) { elLink.value = q.get('link'); readLink(); }

  applySite();
  refresh();
  window.__creditUi = { refresh, elSite, elHandle, elVariant, elLink, readLink };
})();
