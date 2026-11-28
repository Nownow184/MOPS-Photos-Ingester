/* Drag and drop (and paste) of a picture anywhere on the page.
 * - a drop zone on the Photo tab ("Drop a picture here or click to choose"), which is also the click-to-choose area;
 * - dropping a picture anywhere switches to the Photo tab and loads it; a full-page highlight shows while dragging;
 * - the browser's own handling of a dropped file (navigating to it) is always suppressed;
 * - the same file types as the file chooser (its accept list); other files get a friendly message;
 * - several files: the first valid picture is used and the page says so;
 * - while a job is running the drop is ignored with a message (it never touches the running job).
 * Nothing leaves the page: the file is only handed to the existing file input. */

export function setupPictureDrop({ input, zone, overlay, message, activate, isBusy }) {
  const accepted = new Set((input.getAttribute('accept') || '').split(',').map((s) => s.trim().toLowerCase()).filter(Boolean));
  const extOf = (name) => { const i = name.lastIndexOf('.'); return i >= 0 ? name.slice(i).toLowerCase() : ''; };
  const isPicture = (f) => accepted.has(extOf(f.name)) || (f.type.startsWith('image/') && !extOf(f.name));
  const say = (text, bad = true) => { message.textContent = text; message.classList.toggle('bad', bad); message.hidden = !text; };
  const hasFiles = (e) => e.dataTransfer && [...(e.dataTransfer.types || [])].includes('Files');

  function load(files, how) {
    if (isBusy()) { say('A picture is being processed right now. Drop it again when the job has finished.'); return false; }
    const list = [...files];
    if (!list.length) { return false; }
    const f = list.find(isPicture);
    if (!f) {
      say(`${list[0].name || 'That file'} is not a picture type this page accepts. Drop a JPEG, PNG, HEIC, TIFF, WebP or another still picture.`);
      return false;
    }
    activate('photo');
    const dt = new DataTransfer();
    dt.items.add(f);
    input.files = dt.files;
    input.dispatchEvent(new Event('change', { bubbles: true }));
    say(list.length > 1 ? `${list.length} files ${how}: using ${f.name}, the first picture. One picture at a time.` : '', false);
    return true;
  }

  // Page-wide: always stop the browser from opening a dropped file; show the overlay while files are dragged over the page.
  let depth = 0;
  const showOverlay = (on) => { overlay.hidden = !on; document.body.classList.toggle('dragging', on); };
  window.addEventListener('dragenter', (e) => { if (hasFiles(e)) { e.preventDefault(); depth += 1; showOverlay(true); } });
  window.addEventListener('dragover', (e) => { if (hasFiles(e)) { e.preventDefault(); e.dataTransfer.dropEffect = isBusy() ? 'none' : 'copy'; } });
  window.addEventListener('dragleave', (e) => { if (hasFiles(e)) { depth = Math.max(0, depth - 1); if (!depth) { showOverlay(false); } } });
  window.addEventListener('drop', (e) => {
    e.preventDefault();                                   // also for drops outside the zone, and for non-file drops
    depth = 0; showOverlay(false);
    if (hasFiles(e)) { load(e.dataTransfer.files, 'dropped'); }
  });

  // Paste an image (Ctrl+V), when the focus is not in a text field
  document.addEventListener('paste', (e) => {
    const t = e.target;
    if (t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA') && t.type !== 'file') { return; }
    const cd = e.clipboardData;
    let files = cd ? [...(cd.files || [])].filter((f) => f.type.startsWith('image/')) : [];
    if (!files.length && cd && cd.items) {          // some browsers expose a pasted picture only as a clipboard item
      files = [...cd.items].filter((it) => it.kind === 'file' && it.type.startsWith('image/')).map((it) => it.getAsFile()).filter(Boolean);
    }
    if (files.length) {
      e.preventDefault();
      const f = files[0];
      const named = extOf(f.name) ? f : new File([f], 'pasted-image.' + (f.type.split('/')[1] || 'png').replace('jpeg', 'jpg'), { type: f.type });
      load([named], 'pasted');
    }
  });

  // The zone is also the click / keyboard / touch way to choose a file (the existing "Choose..." button keeps working too).
  zone.addEventListener('click', (e) => { if (e.target.closest('label, input, button')) { return; } input.click(); });
  zone.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); input.click(); } });
  zone.addEventListener('dragover', () => zone.classList.add('over'));
  for (const ev of ['dragleave', 'drop']) { zone.addEventListener(ev, () => zone.classList.remove('over')); }
  input.addEventListener('change', () => { if (input.files.length) { say('', false); } });
  return { load };
}
