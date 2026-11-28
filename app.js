/* Tabs, Photo tab and Credit-MXF wiring. All work is local; the only requests are this site's own files. */
import { bindPanel } from './mxf-panel.js';
import { LIMITS } from './engine.js';
import { mountPictureOptions } from './photo-options.js';
import { setupPictureDrop } from './photo-drop.js';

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
const startQ = new URLSearchParams(location.search);
const startTab = startQ.get('tab') || (['credit', 'site', 'link', 'style', 'corner'].some((k) => startQ.has(k)) ? 'credit' : 'photo');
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
let photoDims = null;                    // real (EXIF-oriented) size of the chosen picture; photoBitmap may be a smaller preview
const PREVIEW_MAX = 1280;

// Preview: an approximation of the Converter's first frame for the chosen options (the real graph runs in ffmpeg).
let picOpts = null;
function drawPreview() {
  const W = canvas.width, H = canvas.height;
  g2.filter = 'none'; g2.fillStyle = '#000'; g2.fillRect(0, 0, W, H);
  if (!photoBitmap) { photoNote.textContent = ''; return; }
  const o = picOpts ? picOpts.get() : null;
  const bw = photoBitmap.width, bh = photoBitmap.height;
  const rw = photoDims ? photoDims[0] : bw, rh = photoDims ? photoDims[1] : bh;
  const is169 = Math.abs(rw * 9 - rh * 16) <= Math.floor(rh * 16 / 25);          // the Converter's 4 % tolerance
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
  photoNote.textContent = `${rw}×${rh}${rw * rh > LIMITS.shrinkPixels ? ` (${(rw * rh / 1e6).toFixed(1)} MP, will be resized for the browser)` : ''}: ${what}${o && o.pic_mode !== 'Source' && o.pic_zoom_rate > 0 ? `; zoom to ×${zoom.toFixed(2)} over ${o.pic_dur} s` : ''}`;
}

let photoFmt = 'mxf';
const photoFormat = () => photoFmt;
const photoGo = document.querySelector('#photo-out [data-r="go"]'), photoGoMp4 = $('photo-go-mp4');
photoGo.addEventListener('click', () => { photoFmt = 'mxf'; }, true);      // capture: runs before the panel starts the job
const photo = bindPanel($('photo-out'), {
  kind: 'photo',
  format: photoFormat,
  extraGo: [photoGoMp4],
  canStart: () => Boolean(photoFile.files[0]),
  async getInput() {
    const file = photoFile.files[0];
    if (!file) { throw new Error('Choose an image first.'); }
    if (file.size > LIMITS.maxImageBytes) { throw new Error(`This file is ${(file.size / 1048576).toFixed(1)} MB; the browser limit is ${LIMITS.maxImageBytes / 1048576} MB.`); }
    if (photoDims && photoDims[0] * photoDims[1] > LIMITS.maxImagePixels) {
      throw new Error(`This picture is ${(photoDims[0] * photoDims[1] / 1e6).toFixed(1)} megapixels; the largest this page can decode is ${LIMITS.maxImagePixels / 1e6} MP.`);
    }
    const bad = picOpts.validate();
    if (bad) { throw new Error(bad); }
    const bytes = new Uint8Array(await file.arrayBuffer());
    return { input: { filename: file.name, bytes, options: picOpts.get(), dims: photoDims }, fallbackName: file.name.replace(/\.[^.]+$/, '') };
  },
});
picOpts = mountPictureOptions($('pic-options-body'), () => drawPreview());
photoGoMp4.addEventListener('click', () => { photoFmt = 'mp4'; photo.run(); });

photoFile.addEventListener('change', async () => {
  const file = photoFile.files[0];
  if (photoBitmap) { photoBitmap.close(); photoBitmap = null; }
  photoDims = null;
  photoName.textContent = file ? file.name : 'No image chosen';
  photo.setEnabled(Boolean(file));
  if (file) {
    try {
      if (file.size > LIMITS.maxImageBytes) { throw new Error('too large'); }
      const full = await createImageBitmap(file);                        // EXIF-oriented size; the full-size bitmap is only kept for the size
      photoDims = [full.width, full.height];
      if (full.width > PREVIEW_MAX) {
        photoBitmap = await createImageBitmap(full, { resizeWidth: PREVIEW_MAX, resizeHeight: Math.max(1, Math.round(full.height * PREVIEW_MAX / full.width)), resizeQuality: 'medium' });
        full.close();
      } else { photoBitmap = full; }
    } catch (e) {
      photoNote.textContent = 'This browser cannot preview the format; the encoder will still try to read it.';
    }
  }
  drawPreview();
});
drawPreview();

setupPictureDrop({ input: photoFile, zone: $('photo-drop'), overlay: $('drop-overlay'), message: $('photo-drop-msg'), activate,
  isBusy: () => photo.isRunning() || credit.isRunning() });

window.__photoUi = { photoFile, photo, credit, activate, picOpts };
