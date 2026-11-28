/* Tabs, Photo tab and Credit-MXF wiring. All work is local; the only requests are this site's own files. */
import { bindPanel } from './mxf-panel.js';
import { LIMITS } from './engine.js';
import { mountPictureOptions } from './photo-options.js';

const $ = (id) => document.getElementById(id);

// ---- tabs -----------------------------------------------------------------
const tabs = [...document.querySelectorAll('.tab')];
function activate(name) {
  for (const t of tabs) {
    const on = t.dataset.tab === name;
    t.classList.toggle('is-active', on);
    t.setAttribute('aria-selected', String(on));
    t.tabIndex = on ? 0 : -1;
    $('panel-' + t.dataset.tab).hidden = !on;
  }
}
for (const t of tabs) { t.addEventListener('click', () => activate(t.dataset.tab)); }
const startTab = new URLSearchParams(location.search).get('tab');
if (startTab === 'photo' || startTab === 'credit') { activate(startTab); }

// ---- Credit: FILL + MATTE MXF pair from the frame the tab already renders ----
const credit = bindPanel($('credit-out'), {
  kind: 'credit',
  format: () => 'mxf',
  autoDownload: true,                                   // one click, two files
  canStart: () => Boolean(window.__creditUi && window.__creditUi.getLast()),
  async getInput() {
    const last = window.__creditUi && window.__creditUi.getLast();
    if (!last) { throw new Error('Enter a credit first.'); }
    const g = last.frame.getContext('2d');
    const img = g.getImageData(0, 0, last.frame.width, last.frame.height);   // 1920x1080 RGBA, straight alpha
    return { input: { handle: last.handle, rgba: new Uint8Array(img.data.buffer.slice(0)) }, fallbackName: last.handle };
  },
});
window.__creditUi.onChange = (ok) => credit.setEnabled(ok);
credit.setEnabled(Boolean(window.__creditUi.getLast()));

// ---- Photo ---------------------------------------------------------------
const photoFile = $('photo-file'), photoName = $('photo-name'), photoNote = $('photo-note');
const canvas = $('photo-preview'), g2 = canvas.getContext('2d');
let photoBitmap = null;

// Preview: an approximation of the Converter's first frame for the chosen options (the real graph runs in ffmpeg).
let picOpts = null;
function drawPreview() {
  const W = canvas.width, H = canvas.height;
  g2.filter = 'none'; g2.fillStyle = '#000'; g2.fillRect(0, 0, W, H);
  if (!photoBitmap) { photoNote.textContent = ''; return; }
  const o = picOpts ? picOpts.get() : null;
  const bw = photoBitmap.width, bh = photoBitmap.height;
  const is169 = Math.abs(bw * 9 - bh * 16) <= Math.floor(bh * 16 / 25);          // the Converter's 4 % tolerance
  const ticker = o && o.pic_news_ticker ? Math.round(o.pic_ticker_height * H / 1080) : 0;
  let what;
  if (is169) {
    const s = Math.max(W / bw, H / bh);                                          // 16:9: fills the frame (symmetric crop)
    g2.drawImage(photoBitmap, (W - bw * s) / 2, (H - bh * s) / 2, bw * s, bh * s);
    what = 'fills the frame (16:9)';
  } else {
    const s = Math.max(W / bw, H / bh);                                          // curtain: blurred, darkened copy behind
    g2.filter = `blur(${Math.round(((o ? o.pic_blur : 15) * H) / 270)}px) brightness(${1 + (o ? o.curtain_brightness : -0.08)})`;
    g2.drawImage(photoBitmap, (W - bw * s) / 2 - 6, (H - bh * s) / 2 - 6, bw * s + 12, bh * s + 12);
    g2.filter = 'none';
    const fh = H - ticker;
    const f = Math.min(W / bw, fh / bh);
    g2.drawImage(photoBitmap, (W - bw * f) / 2, ticker ? 0 : (fh - bh * f) / 2, bw * f, bh * f);
    what = 'blurred-background curtain';
  }
  const zoom = o ? 1 + o.pic_zoom_rate * Math.max(1, o.pic_dur * 25 - 1) / 199 : 1;
  photoNote.textContent = `${bw}×${bh}: ${what}${o && o.pic_mode !== 'Source' && o.pic_zoom_rate > 0 ? `; zoom to ×${zoom.toFixed(2)} over ${o.pic_dur} s` : ''}`;
}

const photoFormat = () => (document.querySelector('input[name="photo-format"]:checked') || { value: 'mxf' }).value;
const photo = bindPanel($('photo-out'), {
  kind: 'photo',
  format: photoFormat,
  autoDownload: false,
  canStart: () => Boolean(photoFile.files[0]),
  async getInput() {
    const file = photoFile.files[0];
    if (!file) { throw new Error('Choose an image first.'); }
    if (file.size > LIMITS.maxImageBytes) { throw new Error(`This file is ${(file.size / 1048576).toFixed(1)} MB; the browser limit is ${LIMITS.maxImageBytes / 1048576} MB.`); }
    if (photoBitmap && photoBitmap.width * photoBitmap.height > LIMITS.maxImagePixels) {
      throw new Error(`This picture is ${(photoBitmap.width * photoBitmap.height / 1e6).toFixed(1)} megapixels; the browser limit is ${LIMITS.maxImagePixels / 1e6} MP. Resize it first.`);
    }
    const bytes = new Uint8Array(await file.arrayBuffer());
    return { input: { filename: file.name, bytes, options: picOpts.get() }, fallbackName: file.name.replace(/\.[^.]+$/, '') };
  },
});
picOpts = mountPictureOptions($('pic-options-body'), () => drawPreview());
const photoGo = document.querySelector('#photo-out [data-r="go"]');
function syncPhotoLabel() { photoGo.textContent = photoFormat() === 'mp4' ? 'Make MP4' : 'Make MXF'; }
for (const r of document.querySelectorAll('input[name="photo-format"]')) { r.addEventListener('change', syncPhotoLabel); }
syncPhotoLabel();

photoFile.addEventListener('change', async () => {
  const file = photoFile.files[0];
  if (photoBitmap) { photoBitmap.close(); photoBitmap = null; }
  photoName.textContent = file ? file.name : 'No image chosen';
  photo.setEnabled(Boolean(file));
  if (file) {
    try { photoBitmap = await createImageBitmap(file); } catch (e) {
      photoNote.textContent = 'This browser cannot preview the format; the encoder will still try to read it.';
    }
  }
  drawPreview();
});
drawPreview();

window.__photoUi = { photoFile, photo, credit, activate, picOpts };
