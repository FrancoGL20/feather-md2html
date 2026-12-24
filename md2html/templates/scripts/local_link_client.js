(function () {
  const KIND_META = {
    file: {
      badge: 'Archivo local',
      openLabel: 'Abrir ruta',
      warning: 'Ruta local: es posible que el navegador bloquee la apertura o que el archivo no exista en este equipo.'
    },
    relative: {
      badge: 'Ruta relativa',
      openLabel: 'Intentar abrir',
      warning: 'Ruta relativa local: es posible que no funcione al abrirla desde aquí porque el HTML se guarda en otra carpeta.'
    },
    app: {
      badge: 'Enlace de app',
      openLabel: 'Abrir enlace',
      warning: 'Enlace de aplicación externa: requiere tener la app instalada y puede no abrirse desde aquí.'
    }
  };

  const BLOCKED_SCHEMES = ['javascript:', 'vbscript:', 'data:', 'blob:'];
  const HIDE_DELAY_MS = 180;
  const COPY_RESET_MS = 1800;
  const TOPBAR_SAFE_Y = 58;
  const VIEWPORT_MARGIN = 12;

  let popoverEl = null;
  let badgeEl = null;
  let titleEl = null;
  let pathEl = null;
  let openBtnEl = null;
  let openLabelEl = null;
  let copyBtnEl = null;
  let copyLabelEl = null;
  let warnTextEl = null;

  let activeTrigger = null;
  let pinnedTrigger = null;
  let hideTimer = null;
  let copyTimer = null;

  function isSafeActionHref(href) {
    if (!href) return false;
    const probe = String(href).replace(/[\x00-\x20]+/g, '').toLowerCase();
    for (let i = 0; i < BLOCKED_SCHEMES.length; i++) {
      if (probe.startsWith(BLOCKED_SCHEMES[i])) return false;
    }
    return true;
  }

  function createUiTextSpan(text, extraClass) {
    const span = document.createElement('span');
    span.className = extraClass ? extraClass + ' ui-text' : 'ui-text';
    span.dataset.uiText = text || '';
    return span;
  }

  function createSvg(width, height, pathsMarkup) {
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('width', String(width));
    svg.setAttribute('height', String(height));
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('fill', 'none');
    svg.setAttribute('stroke', 'currentColor');
    svg.setAttribute('stroke-width', '2');
    svg.setAttribute('stroke-linecap', 'round');
    svg.setAttribute('stroke-linejoin', 'round');
    svg.innerHTML = pathsMarkup;
    return svg;
  }

  function fallbackCopyText(text) {
    return new Promise((resolve, reject) => {
      let textarea = null;
      try {
        textarea = document.createElement('textarea');
        textarea.value = text;
        textarea.setAttribute('readonly', '');
        textarea.style.position = 'fixed';
        textarea.style.top = '-9999px';
        textarea.style.left = '-9999px';
        textarea.style.opacity = '0';
        document.body.appendChild(textarea);
        textarea.focus();
        textarea.select();
        const ok = document.execCommand('copy');
        document.body.removeChild(textarea);
        if (ok) resolve();
        else reject(new Error('execCommand copy returned false'));
      } catch (err) {
        if (textarea && textarea.parentNode) textarea.parentNode.removeChild(textarea);
        reject(err);
      }
    });
  }

  function copyToClipboard(text) {
    if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
      return navigator.clipboard.writeText(text).catch(() => fallbackCopyText(text));
    }
    return fallbackCopyText(text);
  }

  function ensurePopover() {
    if (popoverEl) return popoverEl;

    popoverEl = document.createElement('div');
    popoverEl.id = 'local-link-popover';
    popoverEl.setAttribute('role', 'dialog');
    popoverEl.setAttribute('aria-hidden', 'true');

    const header = document.createElement('div');
    header.className = 'local-link-pop-header';

    const iconWrap = document.createElement('span');
    iconWrap.className = 'local-link-pop-icon';
    iconWrap.appendChild(createSvg(13, 13,
      '<path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"></path>'
    ));
    header.appendChild(iconWrap);

    badgeEl = createUiTextSpan('Archivo local', 'local-link-pop-badge');
    header.appendChild(badgeEl);

    titleEl = createUiTextSpan('', 'local-link-pop-title');
    titleEl.hidden = true;
    header.appendChild(titleEl);

    pathEl = document.createElement('div');
    pathEl.className = 'local-link-pop-path ui-text';
    pathEl.dataset.uiText = '';

    const actions = document.createElement('div');
    actions.className = 'local-link-pop-actions';

    openBtnEl = document.createElement('a');
    openBtnEl.className = 'local-link-open-btn';
    openBtnEl.setAttribute('target', '_blank');
    openBtnEl.setAttribute('rel', 'noopener noreferrer');
    openLabelEl = createUiTextSpan('Abrir ruta', '');
    openBtnEl.appendChild(openLabelEl);
    openBtnEl.appendChild(createSvg(12, 12,
      '<path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"></path>' +
      '<polyline points="15 3 21 3 21 9"></polyline>' +
      '<line x1="10" y1="14" x2="21" y2="3"></line>'
    ));
    actions.appendChild(openBtnEl);

    copyBtnEl = document.createElement('button');
    copyBtnEl.type = 'button';
    copyBtnEl.className = 'local-link-copy-btn';
    copyBtnEl.appendChild(createSvg(12, 12,
      '<rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect>' +
      '<path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path>'
    ));
    copyLabelEl = createUiTextSpan('Copiar ruta', '');
    copyBtnEl.appendChild(copyLabelEl);
    copyBtnEl.addEventListener('click', (e) => {
      e.preventDefault();
      e.stopPropagation();
      if (!activeTrigger) return;
      const toCopy = activeTrigger.dataset.localCopy || activeTrigger.dataset.localPath || activeTrigger.dataset.localHref || '';
      if (!toCopy) return;
      copyToClipboard(toCopy).then(() => {
        copyBtnEl.classList.add('copied');
        copyLabelEl.dataset.uiText = '✓ Copiado';
        if (copyTimer) clearTimeout(copyTimer);
        copyTimer = setTimeout(() => {
          copyBtnEl.classList.remove('copied');
          copyLabelEl.dataset.uiText = 'Copiar ruta';
          copyTimer = null;
        }, COPY_RESET_MS);
      }).catch(() => {});
    });
    actions.appendChild(copyBtnEl);

    const warnBox = document.createElement('div');
    warnBox.className = 'local-link-pop-warn';
    warnBox.appendChild(createSvg(13, 13,
      '<path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"></path>' +
      '<line x1="12" y1="9" x2="12" y2="13"></line>' +
      '<line x1="12" y1="17" x2="12.01" y2="17"></line>'
    ));
    warnTextEl = createUiTextSpan(KIND_META.file.warning, '');
    warnBox.appendChild(warnTextEl);

    popoverEl.appendChild(header);
    popoverEl.appendChild(pathEl);
    popoverEl.appendChild(actions);
    popoverEl.appendChild(warnBox);

    popoverEl.addEventListener('mouseenter', cancelHide);
    popoverEl.addEventListener('mouseleave', () => {
      if (!pinnedTrigger) scheduleHide();
    });

    document.body.appendChild(popoverEl);
    return popoverEl;
  }

  function cancelHide() {
    if (hideTimer) {
      clearTimeout(hideTimer);
      hideTimer = null;
    }
  }

  function hidePopover() {
    cancelHide();
    if (activeTrigger) {
      activeTrigger.classList.remove('is-open');
    }
    activeTrigger = null;
    pinnedTrigger = null;
    if (popoverEl) {
      popoverEl.classList.remove('show', 'is-below');
    }
  }

  function scheduleHide() {
    cancelHide();
    hideTimer = setTimeout(() => {
      if (!pinnedTrigger) hidePopover();
    }, HIDE_DELAY_MS);
  }

  function positionPopover(trigger) {
    if (!popoverEl || !trigger) return;
    const rect = trigger.getBoundingClientRect();
    const popW = popoverEl.offsetWidth || 300;
    const popH = popoverEl.offsetHeight || 130;

    let top = rect.top - popH - 8;
    let isBelow = false;
    if (top < TOPBAR_SAFE_Y) {
      top = rect.bottom + 8;
      isBelow = true;
    }
    if (top + popH > window.innerHeight - VIEWPORT_MARGIN) {
      top = Math.max(VIEWPORT_MARGIN, window.innerHeight - popH - VIEWPORT_MARGIN);
    }

    let left = rect.left + (rect.width / 2) - (popW / 2);
    left = Math.max(VIEWPORT_MARGIN, Math.min(left, window.innerWidth - popW - VIEWPORT_MARGIN));

    popoverEl.classList.toggle('is-below', isBelow);
    popoverEl.style.top = Math.round(top) + 'px';
    popoverEl.style.left = Math.round(left) + 'px';
  }

  function resetCopyFeedback() {
    if (copyTimer) {
      clearTimeout(copyTimer);
      copyTimer = null;
    }
    if (copyBtnEl) copyBtnEl.classList.remove('copied');
    if (copyLabelEl) copyLabelEl.dataset.uiText = 'Copiar ruta';
  }

  function showPopover(trigger) {
    if (!trigger) return;
    cancelHide();
    ensurePopover();

    if (activeTrigger && activeTrigger !== trigger) {
      activeTrigger.classList.remove('is-open');
      resetCopyFeedback();
    }

    activeTrigger = trigger;
    activeTrigger.classList.add('is-open');

    const kind = trigger.dataset.localKind || 'file';
    const meta = KIND_META[kind] || KIND_META.file;
    const href = trigger.dataset.localHref || '';
    const displayPath = trigger.dataset.localPath || href;
    const customTitle = trigger.dataset.localTitle || '';

    badgeEl.dataset.uiText = meta.badge;
    openLabelEl.dataset.uiText = meta.openLabel;
    warnTextEl.dataset.uiText = meta.warning;
    pathEl.dataset.uiText = displayPath;
    pathEl.title = displayPath;

    if (customTitle) {
      titleEl.dataset.uiText = '· ' + customTitle;
      titleEl.hidden = false;
    } else {
      titleEl.dataset.uiText = '';
      titleEl.hidden = true;
    }

    if (isSafeActionHref(href)) {
      openBtnEl.setAttribute('href', href);
      openBtnEl.hidden = false;
    } else {
      openBtnEl.removeAttribute('href');
      openBtnEl.hidden = true;
    }

    popoverEl.classList.remove('is-below');
    popoverEl.style.top = '0px';
    popoverEl.style.left = '0px';
    positionPopover(trigger);
    popoverEl.classList.add('show');
  }

  function findTrigger(target) {
    return target && target.closest ? target.closest('.local-link') : null;
  }

  document.addEventListener('mouseover', (e) => {
    const trigger = findTrigger(e.target);
    if (!trigger) return;
    if (pinnedTrigger && pinnedTrigger !== trigger) return;
    showPopover(trigger);
  });

  document.addEventListener('mouseout', (e) => {
    const trigger = findTrigger(e.target);
    if (!trigger) return;
    if (pinnedTrigger) return;
    const related = e.relatedTarget;
    if (related && (trigger.contains(related) || (popoverEl && popoverEl.contains(related)))) {
      return;
    }
    scheduleHide();
  });

  document.addEventListener('focusin', (e) => {
    const trigger = findTrigger(e.target);
    if (!trigger) return;
    showPopover(trigger);
  });

  document.addEventListener('focusout', (e) => {
    const trigger = findTrigger(e.target);
    if (!trigger) return;
    if (pinnedTrigger) return;
    const related = e.relatedTarget;
    if (related && popoverEl && popoverEl.contains(related)) return;
    scheduleHide();
  });

  document.addEventListener('click', (e) => {
    if (popoverEl && popoverEl.contains(e.target)) return;
    const trigger = findTrigger(e.target);
    if (trigger) {
      e.preventDefault();
      if (pinnedTrigger === trigger) {
        hidePopover();
      } else {
        pinnedTrigger = trigger;
        showPopover(trigger);
      }
      return;
    }
    if (activeTrigger) {
      hidePopover();
    }
  });

  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && activeTrigger) {
      hidePopover();
      return;
    }
    if ((e.key === 'Enter' || e.key === ' ') && e.target && e.target.classList && e.target.classList.contains('local-link')) {
      e.preventDefault();
      if (pinnedTrigger === e.target) {
        hidePopover();
      } else {
        pinnedTrigger = e.target;
        showPopover(e.target);
      }
    }
  });

  window.addEventListener('scroll', () => {
    if (activeTrigger) hidePopover();
  }, { passive: true });

  window.addEventListener('resize', () => {
    if (activeTrigger) hidePopover();
  }, { passive: true });
})();
