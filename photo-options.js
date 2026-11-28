/* The Photo tab's picture options: the same controls as the MOPS Converter v1.3.20.31 "Picture Mode (for image files)" frame
 * (converter/gui_options.py): same labels, defaults, ranges, steps, help texts and the same enable/hide/clamp logic.
 * Look and layout follow this page. Values are handed to the picture-graph code (py/web_still.py) unchanged. */

export const PIC_DEFAULTS = Object.freeze({
  pic_mode: 'Fast', pic_blur: 15, curtain_brightness: -0.08, pic_dur: 12, pic_zoom_rate: 0.15,
  pic_canvas: 2.0, pic_alpha_crop: true, pic_news_ticker: false, pic_ticker_height: 200,
  curtain: 'None', auto_crop: 'None', lowpass: 0,
});

const MODES = [['Fast', 'Fast (moving bg)'], ['Standard', 'Standard (curtain)'], ['Shadow', 'Shadow (slow)'],
  ['FastShadow', 'Fast Shadow (moving bg)'], ['Source', 'Source (no zoom)']];

const CURTAINS = [['None', 'None'], ['Fast', 'Fast'], ['Shadow', 'Shadow'], ['AutoFast', 'Auto-Detect'], ['AutoShadow', 'Auto-Detect Shadow']];
const CROPS = [['None', 'Off', ''],
  ['Fit', 'Auto-Fit (detect & letterbox)', 'Detects black bars in the picture and removes them before the picture is placed in the frame.'],
  ['Fill', 'Auto-Fill (detect & fill)', 'Detects black bars in the picture and removes them before the picture is placed in the frame.']];
const LOWPASS = [[0, 'Off'], [1, 'Simple']];

const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
const el = (tag, attrs = {}, ...kids) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === 'class') { e.className = v; } else if (k === 'text') { e.textContent = v; } else { e.setAttribute(k, v); }
  }
  for (const k of kids) { e.append(k); }
  return e;
};

/** Slider + number box + reset button + help text, like the Converter's _make_slider_with_entry (clamped on Enter/blur). */
function sliderRow({ id, label, min, max, step, value, isInt, help, onChange }) {
  const row = el('div', { class: 'prow', id: 'row-' + id });
  const lab = el('label', { class: 'plabel', for: id + '-n', text: label });
  const range = el('input', { type: 'range', id, min, max, step, value });
  const num = el('input', { type: 'number', class: 'num pnum', id: id + '-n', min, max, step, value });
  const reset = el('button', { type: 'button', class: 'btn preset', title: 'Reset to ' + value, text: '↺' });
  const note = help ? el('span', { class: 'phelp', text: help }) : null;
  const fmt = (v) => (isInt ? String(Math.round(v)) : v.toFixed(2));
  const set = (v, fire = true) => {
    v = clamp(Number.isFinite(v) ? v : value, +num.min, +num.max);
    if (isInt) { v = Math.round(v); }
    range.value = String(v); num.value = fmt(v);
    if (fire && onChange) { onChange(v); }
  };
  range.addEventListener('input', () => set(parseFloat(range.value)));
  const commit = () => set(parseFloat(num.value));
  num.addEventListener('change', commit); num.addEventListener('blur', commit);
  num.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); commit(); } });
  reset.addEventListener('click', () => set(value));
  row.append(lab, range, num, reset);
  if (note) { row.append(note); }
  set(value, false);
  return { row, range, num, get: () => parseFloat(num.value), set,
           setMin(m) { range.min = String(m); num.min = String(m); } };
}

export function mountPictureOptions(root, onChange = () => {}) {
  root.textContent = '';
  const fire = () => onChange(api.get());
  // Mode radios
  const modeRow = el('div', { class: 'prow wrap', id: 'pic-modes' });
  for (const [val, txt] of MODES) {
    const input = el('input', { type: 'radio', name: 'pic-mode', value: val });
    if (val === PIC_DEFAULTS.pic_mode) { input.checked = true; }
    modeRow.append(el('label', { class: 'radio' }, input, ' ' + txt));
  }
  const blur = sliderRow({ id: 'pic-blur', label: 'Background blur:', min: 0, max: 40, step: 1, value: 15, isInt: true, help: '(0 = no blur, 40 = heavy)', onChange: fire });
  const dark = sliderRow({ id: 'pic-dark', label: 'Background dark:', min: -0.5, max: 0, step: 0.01, value: -0.08, isInt: false, help: '(-0.5 = very dark)', onChange: fire });

  // Duration (spin box) + Zoom speed share a row in the Converter
  const durRow = el('div', { class: 'prow wrap', id: 'row-pic-dur' });
  const durLab = el('label', { class: 'plabel', for: 'pic-dur', text: 'Duration (sec):' });
  const dur = el('input', { type: 'number', class: 'num pnum', id: 'pic-dur', min: 1, max: 120, step: 1, value: 12 });
  const commitDur = () => { let v = Math.round(parseFloat(dur.value)); v = clamp(Number.isFinite(v) ? v : 12, 1, 120); dur.value = String(v); canvasFloor(); fire(); };
  dur.addEventListener('change', commitDur); dur.addEventListener('blur', commitDur);
  dur.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); commitDur(); } });
  const zoom = sliderRow({ id: 'pic-zoom', label: 'Zoom speed:', min: 0, max: 0.5, step: 0.01, value: 0.15, isInt: false, help: '(0 = no zoom · 0.5 = very fast)', onChange: () => { canvasFloor(); fire(); } });
  durRow.append(durLab, dur, zoom.row);
  zoom.row.classList.add('inrow');

  // Canvas quality with a floor that follows zoom speed x duration, as in the Converter
  const canvas = sliderRow({ id: 'pic-canvas', label: 'Canvas quality:', min: 1.2, max: 3.0, step: 0.1, value: 2.0, isInt: false, onChange: () => { canvasInfo(); fire(); } });
  const info = el('span', { class: 'phelp', id: 'pic-canvas-info' });
  canvas.row.append(info);
  function canvasInfo() {
    const m = canvas.get();
    let w = Math.trunc(1920 * m); w += w % 2;
    let h = Math.trunc(w * 9 / 16); h += h % 2;
    info.textContent = `${w}×${h} canvas  (lower = faster, higher = smoother)`;
  }
  function canvasFloor() {
    const zr = zoom.get(); const d = Math.max(1, Math.round(parseFloat(dur.value)) || 8);
    const totalZoom = zr * Math.max(1, d * 25 - 1) / 199;
    const floor = Math.max(1.1, Math.ceil((1.0 + totalZoom) * 10 - 1e-9) / 10);
    canvas.setMin(floor);
    if (canvas.get() < floor) { canvas.set(floor, false); }
    canvasInfo();
  }

  // Checkboxes
  const alpha = el('input', { type: 'checkbox', id: 'pic-alpha', checked: '' });
  const alphaRow = el('div', { class: 'prow wrap', id: 'row-pic-alpha' }, el('label', { class: 'radio' }, alpha, ' Auto-crop transparent border'),
    el('span', { class: 'phelp', text: '  (removes transparent padding before processing — PNG / WEBP)' }));
  alpha.addEventListener('change', fire);
  const tick = el('input', { type: 'checkbox', id: 'pic-ticker' });
  const tickH = el('input', { type: 'number', class: 'num pnum', id: 'pic-ticker-h', min: 80, max: 400, step: 10, value: 200 });
  const commitTick = () => { let v = Math.round(parseFloat(tickH.value)); v = clamp(Number.isFinite(v) ? v : 200, 80, 400); tickH.value = String(v); fire(); };
  tickH.addEventListener('change', commitTick); tickH.addEventListener('blur', commitTick);
  tickH.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); commitTick(); } });
  tick.addEventListener('change', fire);
  const tickRow = el('div', { class: 'prow wrap', id: 'row-pic-ticker' }, el('label', { class: 'radio' }, tick, ' Reserve bottom for news super'),
    el('label', { class: 'plabel', for: 'pic-ticker-h', text: '  Height (px):' }), tickH,
    el('span', { class: 'phelp', text: '  (photo sits in upper frame, top-anchored)' }));

  // Processing-tab options that reach a still in the Converter: Curtain, Crop Mode, Anti-flicker (same labels and values)
  const radioRow = (id, name, label, items, def, note) => {
    const row = el('div', { class: 'prow wrap', id });
    row.append(el('span', { class: 'plabel', text: label }));
    for (const it of items) {
      const input = el('input', { type: 'radio', name, value: String(it[0]) });
      if (String(it[0]) === String(def)) { input.checked = true; }
      const lab = el('label', { class: 'radio' }, input, ' ' + it[1]);
      if (it[2]) { lab.title = it[2]; }
      row.append(lab);
    }
    if (note) { row.append(el('span', { class: 'phelp', text: note })); }
    return row;
  };
  const curtainRow = radioRow('row-curtain', 'pic-curtain', 'Curtain:', CURTAINS, 'None', '\u2190 crops vertical content from landscape frame');
  const cropRow = radioRow('row-crop', 'pic-crop', 'Crop Mode:', CROPS, 'None', '');
  const lowRow = radioRow('row-lowpass', 'pic-lowpass', 'Anti-flicker (lowpass):', LOWPASS, 0, '  \u2014 fixes flickering fine detail in interlaced output');
  const warn = el('div', { class: 'perr', id: 'pic-warn', role: 'alert' });
  warn.hidden = true;
  const radioVal = (name, def) => (root.querySelector(`input[name="${name}"]:checked`) || { value: def }).value;
  const validate = () => {
    // Converter _validate_combination: Curtain Fast/Shadow cannot be combined with any Crop Mode other than Off
    const msg = (['Fast', 'Shadow'].includes(radioVal('pic-curtain', 'None')) && radioVal('pic-crop', 'None') !== 'None')
      ? 'Curtain (Fast/Shadow) cannot be combined with Auto Crop. Turn one of them off.' : '';
    warn.textContent = msg; warn.hidden = !msg;
    return msg;
  };
  for (const r of [curtainRow, cropRow, lowRow]) { r.addEventListener('change', () => { validate(); fire(); }); }
  root.append(modeRow, blur.row, dark.row, durRow, canvas.row, alphaRow, tickRow, curtainRow, cropRow, lowRow, warn);

  // Source mode hides the background/zoom rows (no curtain, no zoom); a user mode change resets the canvas to 2.0
  const hideInSource = [blur.row, dark.row, durRow, canvas.row];
  function modeChanged(resetCanvas) {
    const m = api.mode();
    for (const r of hideInSource) { r.hidden = (m === 'Source'); }
    if (resetCanvas && m !== 'Source') { canvas.set(2.0, false); canvasFloor(); }
    fire();
  }
  for (const r of modeRow.querySelectorAll('input')) { r.addEventListener('change', () => modeChanged(true)); }

  const api = {
    mode: () => (modeRow.querySelector('input:checked') || { value: 'Fast' }).value,
    get() {
      return {
        pic_mode: api.mode(), pic_blur: Math.round(blur.get()), curtain_brightness: Math.round(dark.get() * 100) / 100,
        pic_dur: Math.round(parseFloat(dur.value)) || 12, pic_zoom_rate: Math.round(zoom.get() * 100) / 100,
        pic_canvas: Math.round(canvas.get() * 10) / 10, pic_alpha_crop: alpha.checked,
        pic_news_ticker: tick.checked, pic_ticker_height: Math.round(parseFloat(tickH.value)) || 200,
        curtain: radioVal('pic-curtain', 'None'), auto_crop: radioVal('pic-crop', 'None'), lowpass: parseInt(radioVal('pic-lowpass', '0'), 10),
      };
    },
  };
  api.validate = validate;
  api.set = (o) => {                       // used by "load settings"-style callers and by the test harness
    if (o.pic_mode) { const r = modeRow.querySelector(`input[value="${o.pic_mode}"]`); if (r) { r.checked = true; } modeChanged(false); }
    if (o.pic_blur !== undefined) { blur.set(o.pic_blur, false); }
    if (o.curtain_brightness !== undefined) { dark.set(o.curtain_brightness, false); }
    if (o.pic_dur !== undefined) { dur.value = String(o.pic_dur); }
    if (o.pic_zoom_rate !== undefined) { zoom.set(o.pic_zoom_rate, false); }
    canvasFloor();
    if (o.pic_canvas !== undefined) { canvas.set(o.pic_canvas, false); canvasInfo(); }
    if (o.pic_alpha_crop !== undefined) { alpha.checked = o.pic_alpha_crop; }
    if (o.pic_news_ticker !== undefined) { tick.checked = o.pic_news_ticker; }
    if (o.pic_ticker_height !== undefined) { tickH.value = String(o.pic_ticker_height); }
    for (const [k, name] of [['curtain', 'pic-curtain'], ['auto_crop', 'pic-crop'], ['lowpass', 'pic-lowpass']]) {
      if (o[k] !== undefined) { const r = root.querySelector(`input[name="${name}"][value="${o[k]}"]`); if (r) { r.checked = true; } }
    }
    validate(); fire();
  };
  canvasFloor(); modeChanged(false);
  return api;
}
