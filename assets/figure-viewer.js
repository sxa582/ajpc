(() => {
  'use strict';
  const selector = '.article-figure img, .native-source .source-fig img, .abstract-body img.abstract-figure';
  const prepared = new WeakSet();
  let dialog, enlarged, stage, caption, original, opener, fitWidth = 0, scale = 1, previousOverflow = '';
  function captionFor(image) {
    const figure = image.closest('.article-figure, .source-fig');
    if (figure) return figure.textContent.replace(/\s+/g, ' ').trim();
    const paragraph = image.closest('p');
    for (const sibling of [paragraph?.previousElementSibling, paragraph?.nextElementSibling]) {
      if (/^(?:figure|fig\.)\s*\d/i.test(sibling?.textContent.trim() || '')) return sibling.textContent.trim();
    }
    return image.alt || 'Article figure';
  }
  function resize(fit = false) {
    if (!enlarged?.naturalWidth) return;
    if (fit) scale = 1;
    fitWidth = Math.min(enlarged.naturalWidth, stage.clientWidth - 24, (stage.clientHeight - 24) * enlarged.naturalWidth / enlarged.naturalHeight);
    enlarged.style.width = `${Math.max(1, fitWidth * scale)}px`;
    dialog.querySelector('[data-figure-zoom-out]').disabled = scale <= 1;
    dialog.querySelector('[data-figure-zoom-in]').disabled = scale >= 4;
    if (fit) { stage.scrollLeft = 0; stage.scrollTop = 0; }
  }
  function create() {
    if (dialog) return;
    dialog = document.createElement('dialog');
    dialog.className = 'figure-viewer'; dialog.id = 'figureViewer';
    dialog.setAttribute('aria-labelledby', 'figureViewerTitle');
    dialog.setAttribute('aria-describedby', 'figureViewerCaption');
    dialog.innerHTML = '<div class="figure-viewer-toolbar"><h2 id="figureViewerTitle">Figure viewer</h2><div><button type="button" data-figure-zoom-out aria-label="Zoom out">−</button><button type="button" data-figure-zoom-in aria-label="Zoom in">+</button><button type="button" data-figure-fit>Fit</button><a target="_blank" rel="noopener noreferrer" data-figure-original>Open original ↗</a><button type="button" data-figure-close aria-label="Close figure viewer">Close ×</button></div></div><div class="figure-viewer-stage"><img alt="" /></div><p class="figure-viewer-caption" id="figureViewerCaption"></p>';
    document.body.appendChild(dialog);
    stage = dialog.querySelector('.figure-viewer-stage'); enlarged = stage.querySelector('img');
    caption = dialog.querySelector('.figure-viewer-caption'); original = dialog.querySelector('[data-figure-original]');
    enlarged.addEventListener('load', () => resize(true));
    dialog.querySelector('[data-figure-zoom-in]').onclick = () => { scale = Math.min(4, scale + .5); resize(); };
    dialog.querySelector('[data-figure-zoom-out]').onclick = () => { scale = Math.max(1, scale - .5); resize(); };
    dialog.querySelector('[data-figure-fit]').onclick = () => resize(true);
    dialog.querySelector('[data-figure-close]').onclick = () => dialog.close();
    dialog.addEventListener('click', event => { if (event.target === dialog) dialog.close(); });
    dialog.addEventListener('close', () => {
      document.documentElement.style.overflow = previousOverflow;
      opener?.focus({preventScroll:true});
    });
    window.addEventListener('resize', () => { if (dialog.open) resize(); });
  }
  function open(image, trigger) {
    create();
    const url = new URL(image.currentSrc || image.src, document.baseURI);
    if (!['http:', 'https:'].includes(url.protocol)) return;
    opener = trigger;
    caption.textContent = captionFor(image);
    enlarged.alt = image.alt || caption.textContent;
    original.href = url.href; scale = 1;
    previousOverflow = document.documentElement.style.overflow;
    document.documentElement.style.overflow = 'hidden';
    dialog.showModal();
    enlarged.src = url.href;
    if (enlarged.complete) window.requestAnimationFrame(() => resize(true));
  }
  function prepare() {
    document.querySelectorAll(selector).forEach(image => {
      if (prepared.has(image)) return;
      prepared.add(image);
      image.dataset.figureZoom = '';
      image.title = 'Open enlarged figure';
      const link = image.closest('a');
      if (link) {
        link.dataset.figureZoomLink = '';
        link.setAttribute('aria-haspopup', 'dialog');
      } else {
        image.tabIndex = 0; image.setAttribute('role', 'button');
        image.setAttribute('aria-haspopup', 'dialog');
        image.setAttribute('aria-label', `Enlarge figure: ${image.alt || captionFor(image)}`);
      }
    });
  }
  document.addEventListener('click', event => {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || event.button !== 0) return;
    const trigger = event.target.closest('[data-figure-zoom], [data-figure-zoom-link]');
    if (!trigger) return;
    const image = trigger.matches('img') ? trigger : trigger.querySelector('img[data-figure-zoom]');
    if (image) { event.preventDefault(); open(image, trigger); }
  });
  document.addEventListener('keydown', event => {
    if (!['Enter', ' '].includes(event.key) || !event.target.matches('img[data-figure-zoom]')) return;
    event.preventDefault(); open(event.target, event.target);
  });
  new MutationObserver(prepare).observe(document.getElementById('readerRoot') || document.querySelector('.abstract-body') || document.body, {childList:true, subtree:true});
  prepare();
})();
