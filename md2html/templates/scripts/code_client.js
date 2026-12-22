const _codeStates = {};
let _codeGlobalState = null;

function _getCodeStorageKey(codeId) {
  const base = 'apple-md-code-state:' + codeId;
  if (typeof getDocStorageKey === 'function') {
    return getDocStorageKey(base);
  }
  return base + ':' + (window.location.pathname || 'doc');
}

function _getGlobalCodeStorageKey() {
  const base = 'apple-md-global-code';
  if (typeof getDocStorageKey === 'function') {
    return getDocStorageKey(base);
  }
  return base + ':' + (window.location.pathname || 'doc');
}

function _getDefaultCodeState() {
  const ds = document.documentElement ? document.documentElement.dataset : {};
  return {
    wrap: ds.defaultCodeWrap !== 'false',
    synced: ds.defaultElementsSync !== 'false'
  };
}

function _loadGlobalCodeState() {
  const defaults = _getDefaultCodeState();
  const base = { wrap: defaults.wrap };
  try {
    const raw = localStorage.getItem(_getGlobalCodeStorageKey());
    if (!raw) return base;
    const saved = JSON.parse(raw);
    if (!saved || typeof saved !== 'object') return base;
    return {
      wrap: typeof saved.wrap === 'boolean' ? saved.wrap : base.wrap
    };
  } catch (e) {
    return base;
  }
}

function _saveGlobalCodeState(globalState) {
  try {
    localStorage.setItem(_getGlobalCodeStorageKey(), JSON.stringify({
      wrap: globalState.wrap !== false
    }));
  } catch (e) {}
}

function _getGlobalCodeState() {
  if (!_codeGlobalState) {
    _codeGlobalState = _loadGlobalCodeState();
  }
  return _codeGlobalState;
}

function _loadCodeState(codeId) {
  const defaults = _getDefaultCodeState();
  const globalState = _getGlobalCodeState();
  const fallback = { wrap: globalState.wrap, synced: defaults.synced };
  try {
    const raw = localStorage.getItem(_getCodeStorageKey(codeId));
    if (!raw) return fallback;
    const saved = JSON.parse(raw);
    if (!saved || typeof saved !== 'object') return fallback;
    const synced = typeof saved.synced === 'boolean' ? saved.synced : fallback.synced;
    if (synced) {
      return { wrap: globalState.wrap, synced: true };
    }
    return {
      wrap: typeof saved.wrap === 'boolean' ? saved.wrap : fallback.wrap,
      synced: false
    };
  } catch (e) {
    return fallback;
  }
}

function _saveCodeState(codeId, state) {
  try {
    localStorage.setItem(_getCodeStorageKey(codeId), JSON.stringify({
      wrap: state.wrap !== false,
      synced: state.synced !== false
    }));
  } catch (e) {}
}

function _getCodeState(codeId) {
  if (!_codeStates[codeId]) {
    _codeStates[codeId] = _loadCodeState(codeId);
  }
  return _codeStates[codeId];
}

function _getAllCodeBlocks() {
  return Array.from(document.querySelectorAll('.code-block'));
}

function _getCodeId(block, fallbackIdx) {
  if (!block) return '';
  if (!block.dataset.codeId) {
    block.dataset.codeId = 'code-' + ((fallbackIdx != null ? fallbackIdx : 0) + 1);
  }
  return block.dataset.codeId;
}

function _findCodeBlock(codeId) {
  const blocks = _getAllCodeBlocks();
  for (let i = 0; i < blocks.length; i++) {
    if (_getCodeId(blocks[i], i) === codeId) {
      return blocks[i];
    }
  }
  return null;
}

function _applyCodeStateToBlock(block, codeId, state, persist) {
  if (!block) return;
  const safeState = {
    wrap: state.wrap !== false,
    synced: state.synced !== false
  };
  _codeStates[codeId] = safeState;

  block.classList.toggle('no-wrap', !safeState.wrap);
  const wrapBtn = block.querySelector('.wrap-btn');
  if (wrapBtn) {
    wrapBtn.classList.toggle('active', safeState.wrap);
    wrapBtn.setAttribute('aria-pressed', safeState.wrap ? 'true' : 'false');
    wrapBtn.title = safeState.wrap ? 'Desactivar ajuste de línea' : 'Activar ajuste de línea';
  }

  const syncBtn = block.querySelector('.sync-btn');
  if (syncBtn) {
    syncBtn.classList.toggle('active', safeState.synced);
    syncBtn.setAttribute('aria-pressed', safeState.synced ? 'true' : 'false');
    syncBtn.title = safeState.synced
      ? 'Sincronizado con el documento (clic para independizar)'
      : 'Independiente (clic para sincronizar con el documento)';
    const label = syncBtn.querySelector('.ui-text');
    if (label) {
      label.dataset.uiText = safeState.synced ? 'Sync' : 'Local';
    }
  }

  if (persist) {
    _saveCodeState(codeId, safeState);
  }
}

function updateGlobalCodeControlsUi() {
  const g = _getGlobalCodeState();
  const blocks = _getAllCodeBlocks();
  const syncedCount = blocks.filter((b, i) => _getCodeState(_getCodeId(b, i)).synced !== false).length;

  const statusEl = document.getElementById('global-code-sync-status');
  if (statusEl) {
    statusEl.dataset.uiText = syncedCount + '/' + blocks.length + ' sync';
  }
  const resyncBtn = document.getElementById('global-code-resync-btn');
  if (resyncBtn) {
    resyncBtn.hidden = syncedCount === blocks.length;
  }

  const wrapBtn = document.getElementById('global-code-wrap-btn');
  if (wrapBtn) {
    const isWrap = g.wrap !== false;
    wrapBtn.classList.toggle('active', isWrap);
    wrapBtn.setAttribute('aria-pressed', isWrap ? 'true' : 'false');
    const label = wrapBtn.querySelector('.ui-text');
    if (label) {
      label.dataset.uiText = isWrap ? 'Ajuste activo' : 'Scroll horizontal';
    }
  }
}

function setAllCodeWrap(enabled) {
  _codeGlobalState = { wrap: !!enabled };
  _saveGlobalCodeState(_codeGlobalState);

  _getAllCodeBlocks().forEach((block, i) => {
    const codeId = _getCodeId(block, i);
    const cur = _getCodeState(codeId);
    _applyCodeStateToBlock(block, codeId, {
      wrap: _codeGlobalState.wrap,
      synced: cur.synced
    }, true);
  });
  updateGlobalCodeControlsUi();
}

function toggleAllCodeWrap() {
  const g = _getGlobalCodeState();
  setAllCodeWrap(g.wrap === false);
}

function toggleCodeSync(btnOrId) {
  const block = typeof btnOrId === 'string'
    ? _findCodeBlock(btnOrId)
    : (btnOrId && btnOrId.closest ? btnOrId.closest('.code-block') : null);
  if (!block) return;

  const idx = _getAllCodeBlocks().indexOf(block);
  const codeId = _getCodeId(block, idx >= 0 ? idx : 0);
  const cur = _getCodeState(codeId);
  const nextSynced = cur.synced === false;

  if (nextSynced) {
    const g = _getGlobalCodeState();
    _applyCodeStateToBlock(block, codeId, { wrap: g.wrap, synced: true }, true);
  } else {
    _applyCodeStateToBlock(block, codeId, { wrap: cur.wrap, synced: false }, true);
  }
  updateGlobalCodeControlsUi();
}

function resyncAllCode() {
  const g = _getGlobalCodeState();
  _getAllCodeBlocks().forEach((block, i) => {
    const codeId = _getCodeId(block, i);
    _applyCodeStateToBlock(block, codeId, { wrap: g.wrap, synced: true }, true);
  });
  updateGlobalCodeControlsUi();
}

function toggleCodeWrap(btn) {
  const block = btn && btn.closest ? btn.closest('.code-block') : null;
  if (!block) return;

  const blocks = _getAllCodeBlocks();
  const idx = blocks.indexOf(block);
  const codeId = _getCodeId(block, idx >= 0 ? idx : 0);
  const cur = _getCodeState(codeId);
  const nextWrap = !cur.wrap;

  if (cur.synced === false) {
    _applyCodeStateToBlock(block, codeId, { wrap: nextWrap, synced: false }, true);
    updateGlobalCodeControlsUi();
    return;
  }

  _codeGlobalState = { wrap: nextWrap };
  _saveGlobalCodeState(_codeGlobalState);

  blocks.forEach((b, i) => {
    const id = _getCodeId(b, i);
    const st = _getCodeState(id);
    if (id === codeId || st.synced !== false) {
      _applyCodeStateToBlock(b, id, { wrap: nextWrap, synced: true }, true);
    }
  });
  updateGlobalCodeControlsUi();
}

function initCodeSyncBlocks() {
  const blocks = _getAllCodeBlocks();
  const total = blocks.length;
  blocks.forEach((block, idx) => {
    const codeId = _getCodeId(block, idx);
    if (total > 1) {
      const langLabel = block.querySelector('.code-header > .ui-text');
      if (langLabel && !langLabel.dataset.baseLang) {
        langLabel.dataset.baseLang = langLabel.dataset.uiText || 'CODE';
        langLabel.dataset.uiText = langLabel.dataset.baseLang + ' · ' + (idx + 1) + '/' + total;
      }
    }
    const state = _loadCodeState(codeId);
    _applyCodeStateToBlock(block, codeId, state, false);
  });
  updateGlobalCodeControlsUi();
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', initCodeSyncBlocks);
} else {
  initCodeSyncBlocks();
}
