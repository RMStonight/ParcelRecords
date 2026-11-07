'use strict';
document.querySelectorAll('form[data-confirm]').forEach((form) => {
  form.addEventListener('submit', (event) => {
    if (!window.confirm(form.dataset.confirm)) event.preventDefault();
  });
});
document.querySelectorAll('[data-upload-preview]').forEach((preview) => {
  const uploads = document.getElementById(preview.dataset.uploadPreview);
  let previewURLs = [];
  if (!uploads) return;
  uploads.setAttribute('aria-describedby', 'photo-limits');
  uploads.addEventListener('change', () => {
    previewURLs.forEach((url) => URL.revokeObjectURL(url));
    previewURLs = [];
    preview.replaceChildren();
    Array.from(uploads.files).slice(0, 5).forEach((file) => {
      const figure = document.createElement('figure');
      const caption = document.createElement('figcaption');
      caption.textContent = file.name;
      // Browser preview support differs from server decoding support (notably HEIC/TIFF).
      if (['image/jpeg', 'image/png', 'image/webp', 'image/avif', 'image/gif', 'image/bmp'].includes(file.type)) {
        const img = document.createElement('img');
        const url = URL.createObjectURL(file);
        previewURLs.push(url);
        img.alt = file.name;
        img.addEventListener('error', () => {
          img.remove();
          caption.textContent = file.name + '（保存后查看）';
        }, {once: true});
        img.src = url;
        figure.append(img);
      } else {
        caption.textContent = file.name + '（保存后查看）';
      }
      figure.append(caption);
      preview.append(figure);
    });
  });
});

// Native links remain usable without JavaScript or dialog support.
const photoDialog = document.querySelector('[data-photo-dialog]');
if (photoDialog && typeof photoDialog.showModal === 'function') {
  const title = photoDialog.querySelector('#photo-dialog-title');
  const stage = photoDialog.querySelector('[data-photo-image]');
  const status = photoDialog.querySelector('[data-photo-status]');
  const original = photoDialog.querySelector('[data-photo-original]');
  const previous = photoDialog.querySelector('[data-photo-previous]');
  const next = photoDialog.querySelector('[data-photo-next]');
  let gallery = [];
  let index = 0;
  let trigger = null;

  function showPhoto() {
    const link = gallery[index];
    title.textContent = link.dataset.caption;
    original.href = link.href;
    previous.disabled = index === 0;
    next.disabled = index === gallery.length - 1;
    status.textContent = '正在加载照片…';
    const img = document.createElement('img');
    img.alt = link.dataset.caption;
    img.addEventListener('load', () => {
      if (stage.firstChild === img) status.textContent = '';
    });
    img.addEventListener('error', () => {
      if (stage.firstChild === img) {
        img.hidden = true;
        status.textContent = '照片无法加载，可能已移除或登录已失效。可在新窗口打开后检查。';
      }
    });
    stage.replaceChildren(img);
    img.src = link.href;
  }

  document.querySelectorAll('[data-photo-preview]').forEach((link) => {
    link.addEventListener('click', (event) => {
      if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      trigger = link;
      gallery = Array.from(link.closest('[data-photo-gallery]').querySelectorAll('[data-photo-preview]'));
      index = gallery.indexOf(link);
      showPhoto();
      photoDialog.showModal();
      document.body.classList.add('photo-preview-open');
    });
  });
  previous.addEventListener('click', () => { if (index > 0) { index -= 1; showPhoto(); } });
  next.addEventListener('click', () => { if (index < gallery.length - 1) { index += 1; showPhoto(); } });
  photoDialog.querySelector('[data-photo-close]').addEventListener('click', () => photoDialog.close());
  photoDialog.addEventListener('keydown', (event) => {
    if (event.key === 'ArrowLeft' && index > 0) { event.preventDefault(); index -= 1; showPhoto(); }
    if (event.key === 'ArrowRight' && index < gallery.length - 1) { event.preventDefault(); index += 1; showPhoto(); }
  });
  photoDialog.addEventListener('click', (event) => {
    if (event.target !== photoDialog) return;
    const box = photoDialog.getBoundingClientRect();
    if (event.clientX < box.left || event.clientX > box.right || event.clientY < box.top || event.clientY > box.bottom) photoDialog.close();
  });
  photoDialog.addEventListener('close', () => {
    stage.replaceChildren();
    original.removeAttribute('href');
    document.body.classList.remove('photo-preview-open');
    if (trigger) trigger.focus({preventScroll: true});
    gallery = [];
  });
}
