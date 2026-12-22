const _tableStates = {};
const _tableCopyTimers = {};
let _tableGlobalState = null;

function _getTableStorageKey(tableId) {
  const base = 'apple-md-table-state:' + tableId;
  if (typeof getDocStorageKey === 'function') {
    return getDocStorageKey(base);
  }
  return base + ':' + (window.location.pathname || 'doc');
}

function _getGlobalTableStorageKey() {
  const base = 'apple-md-global-tables';
  if (typeof getDocStorageKey === 'function') {
    return getDocStorageKey(base);
  }
  return base + ':' + (window.location.pathname || 'doc');
}

function getDefaultTableState() {
  const ds = document.documentElement ? document.documentElement.dataset : {};
  return {
    view: ds.defaultTableView === 'list' ? 'list' : 'table',
    showHeaders: ds.defaultTableListHeaders !== 'false',
    listStyle: ds.defaultTableListStyle === 'ol' ? 'ol' : 'ul',
    synced: ds.defaultElementsSync !== 'false'
  };
}

function loadGlobalTableState() {
  const defaults = getDefaultTableState();
  const base = {
    view: defaults.view,
    showHeaders: defaults.showHeaders,
    listStyle: defaults.listStyle
  };
  try {
    const raw = localStorage.getItem(_getGlobalTableStorageKey());
    if (!raw) return base;
    const saved = JSON.parse(raw);
    if (!saved || typeof saved !== 'object') return base;
    return {
      view: saved.view === 'list' || saved.view === 'table' ? saved.view : base.view,
      showHeaders: typeof saved.showHeaders === 'boolean' ? saved.showHeaders : base.showHeaders,
      listStyle: saved.listStyle === 'ol' || saved.listStyle === 'ul' ? saved.listStyle : base.listStyle
    };
  } catch (e) {
    return base;
  }
}

function saveGlobalTableState(globalState) {
  try {
    localStorage.setItem(_getGlobalTableStorageKey(), JSON.stringify({
      view: globalState.view === 'list' ? 'list' : 'table',
      showHeaders: globalState.showHeaders !== false,
      listStyle: globalState.listStyle === 'ol' ? 'ol' : 'ul'
    }));
  } catch (e) {}
}

function _getGlobalTableState() {
  if (!_tableGlobalState) {
    _tableGlobalState = loadGlobalTableState();
  }
  return _tableGlobalState;
}

function loadTableState(tableId) {
  const defaults = getDefaultTableState();
  const globalState = _getGlobalTableState();
  const fallback = {
    view: globalState.view,
    showHeaders: globalState.showHeaders,
    listStyle: globalState.listStyle,
    synced: defaults.synced
  };
  try {
    const raw = localStorage.getItem(_getTableStorageKey(tableId));
    if (!raw) return fallback;
    const saved = JSON.parse(raw);
    if (!saved || typeof saved !== 'object') return fallback;
    const synced = typeof saved.synced === 'boolean' ? saved.synced : fallback.synced;
    if (synced) {
      return {
        view: globalState.view,
        showHeaders: globalState.showHeaders,
        listStyle: globalState.listStyle,
        synced: true
      };
    }
    return {
      view: saved.view === 'list' || saved.view === 'table' ? saved.view : fallback.view,
      showHeaders: typeof saved.showHeaders === 'boolean' ? saved.showHeaders : fallback.showHeaders,
      listStyle: saved.listStyle === 'ol' || saved.listStyle === 'ul' ? saved.listStyle : fallback.listStyle,
      synced: false
    };
  } catch (e) {
    return fallback;
  }
}

function saveTableState(tableId, state) {
  try {
    localStorage.setItem(_getTableStorageKey(tableId), JSON.stringify({
      view: state.view === 'list' ? 'list' : 'table',
      showHeaders: state.showHeaders !== false,
      listStyle: state.listStyle === 'ol' ? 'ol' : 'ul',
      synced: state.synced !== false
    }));
  } catch (e) {}
}

function _getTableState(tableId) {
  if (!_tableStates[tableId]) {
    _tableStates[tableId] = loadTableState(tableId);
  }
  return _tableStates[tableId];
}

function parseRawTableData(block) {
  if (block && block.dataset && block.dataset.rawTable) {
    try {
      const parsed = JSON.parse(block.dataset.rawTable);
      if (parsed && Array.isArray(parsed.headers) && Array.isArray(parsed.rows)) {
        return {
          headers: parsed.headers.map(h => String(h == null ? '' : h)),
          alignments: Array.isArray(parsed.alignments) ? parsed.alignments : [],
          rows: parsed.rows.map(r => Array.isArray(r) ? r.map(c => String(c == null ? '' : c)) : [])
        };
      }
    } catch (e) {}
  }

  const headers = [];
  const rows = [];
  if (block) {
    const table = block.querySelector('table');
    if (table) {
      table.querySelectorAll('thead tr th').forEach(th => {
        headers.push((th.textContent || '').trim());
      });
      table.querySelectorAll('tbody tr').forEach(tr => {
        const row = [];
        tr.querySelectorAll('td').forEach(td => {
          row.push((td.textContent || '').trim());
        });
        rows.push(row);
      });
    }
  }
  return {
    headers: headers,
    alignments: headers.map(() => ''),
    rows: rows
  };
}

function _isCellMeaningful(el) {
  if (!el) return false;
  if ((el.textContent || '').trim() !== '') return true;
  return !!el.querySelector('img, svg, mjx-container, input');
}

function _cloneCellNodes(srcEl, targetEl) {
  if (!srcEl || !targetEl) return;
  for (let child = srcEl.firstChild; child; child = child.nextSibling) {
    targetEl.appendChild(child.cloneNode(true));
  }
}

function _trimTrailingColon(el) {
  let last = el.lastChild;
  while (last) {
    if (last.nodeType === Node.TEXT_NODE) {
      const txt = last.nodeValue || '';
      const trimmed = txt.replace(/:\s*$/, '').replace(/\s+$/, '');
      last.nodeValue = trimmed;
      if (trimmed.length > 0) return;
      const prev = last.previousSibling;
      el.removeChild(last);
      last = prev;
    } else if (last.nodeType === Node.ELEMENT_NODE) {
      _trimTrailingColon(last);
      return;
    } else {
      last = last.previousSibling;
    }
  }
}

function _appendLabelSpan(parentEl, headerTh) {
  const labelSpan = document.createElement('span');
  labelSpan.className = 'table-list-label';
  _cloneCellNodes(headerTh, labelSpan);
  _trimTrailingColon(labelSpan);
  labelSpan.appendChild(document.createTextNode(':'));
  parentEl.appendChild(labelSpan);
}

function renderTableListView(block, state) {
  const listViewEl = block.querySelector('.table-list-view');
  const tableEl = block.querySelector('.table-container table');
  if (!listViewEl || !tableEl) return;

  const headers = Array.from(tableEl.querySelectorAll('thead tr th'));
  const rows = Array.from(tableEl.querySelectorAll('tbody tr'));
  const colCount = Math.max(
    headers.length,
    rows.reduce((max, tr) => Math.max(max, tr.querySelectorAll('td').length), 0)
  );

  listViewEl.innerHTML = '';

  if (rows.length === 0) {
    const emptyP = document.createElement('p');
    emptyP.className = 'table-list-empty';
    emptyP.textContent = 'Tabla sin filas.';
    listViewEl.appendChild(emptyP);
    return;
  }

  const rootTag = state.listStyle === 'ol' ? 'ol' : 'ul';
  const rootList = document.createElement(rootTag);
  rootList.className = 'table-list-root';

  rows.forEach((tr, rIdx) => {
    const tds = Array.from(tr.querySelectorAll('td'));
    if (tds.length === 0) return;

    const li = document.createElement('li');
    li.className = 'table-list-item';

    const primaryDiv = document.createElement('div');
    primaryDiv.className = 'table-list-primary';

    if (state.showHeaders && headers[0] && _isCellMeaningful(headers[0])) {
      _appendLabelSpan(primaryDiv, headers[0]);
    }

    const valSpan = document.createElement('span');
    valSpan.className = 'table-list-value';
    if (tds[0] && _isCellMeaningful(tds[0])) {
      _cloneCellNodes(tds[0], valSpan);
    } else if (state.showHeaders) {
      valSpan.textContent = '—';
      valSpan.classList.add('table-list-empty');
    } else {
      valSpan.textContent = 'Fila ' + (rIdx + 1);
      valSpan.classList.add('table-list-empty');
    }
    primaryDiv.appendChild(valSpan);
    li.appendChild(primaryDiv);

    const secondaryCols = [];
    for (let c = 1; c < colCount; c++) {
      if (tds[c] && _isCellMeaningful(tds[c])) {
        secondaryCols.push(c);
      }
    }

    if (secondaryCols.length > 0) {
      const subList = document.createElement('ul');
      subList.className = 'table-list-sub';
      secondaryCols.forEach(c => {
        const subLi = document.createElement('li');
        subLi.className = 'table-list-sub-item';
        if (state.showHeaders && headers[c] && _isCellMeaningful(headers[c])) {
          _appendLabelSpan(subLi, headers[c]);
        }
        const subVal = document.createElement('span');
        subVal.className = 'table-list-value';
        _cloneCellNodes(tds[c], subVal);
        subLi.appendChild(subVal);
        subList.appendChild(subLi);
      });
      li.appendChild(subList);
    }

    rootList.appendChild(li);
  });

  listViewEl.appendChild(rootList);

  if (window.MathJax && typeof window.MathJax.typesetPromise === 'function') {
    const hasUnrenderedMath = Array.from(listViewEl.querySelectorAll('.math-inline, .math-block')).some(
      el => !el.querySelector('mjx-container')
    );
    if (hasUnrenderedMath) {
      window.MathJax.typesetPromise([listViewEl]).catch(() => {});
    }
  }
}

function _setButtonUiText(btn, text) {
  if (!btn) return;
  const label = btn.querySelector('.ui-text');
  if (label) {
    label.dataset.uiText = text;
  }
}

function applyTableState(tableId, state, persist) {
  const block = document.getElementById(tableId);
  if (!block) return;

  const safeState = {
    view: state.view === 'list' ? 'list' : 'table',
    showHeaders: state.showHeaders !== false,
    listStyle: state.listStyle === 'ol' ? 'ol' : 'ul',
    synced: state.synced !== false
  };
  _tableStates[tableId] = safeState;

  const isList = safeState.view === 'list';
  block.classList.toggle('is-list-view', isList);

  const tableContainer = block.querySelector('.table-container');
  const listViewEl = block.querySelector('.table-list-view');
  if (isList) {
    renderTableListView(block, safeState);
    if (tableContainer) {
      tableContainer.hidden = true;
      tableContainer.setAttribute('aria-hidden', 'true');
    }
    if (listViewEl) {
      listViewEl.hidden = false;
      listViewEl.removeAttribute('aria-hidden');
    }
  } else {
    if (tableContainer) {
      tableContainer.hidden = false;
      tableContainer.removeAttribute('aria-hidden');
    }
    if (listViewEl) {
      listViewEl.hidden = true;
      listViewEl.setAttribute('aria-hidden', 'true');
    }
  }

  block.querySelectorAll('.table-seg-btn[data-view-target]').forEach(btn => {
    const target = btn.getAttribute('data-view-target');
    const active = target === safeState.view;
    btn.classList.toggle('active', active);
    btn.setAttribute('aria-pressed', active ? 'true' : 'false');
  });

  const headersBtn = block.querySelector('.table-headers-btn');
  if (headersBtn) {
    headersBtn.classList.toggle('active', safeState.showHeaders);
    headersBtn.setAttribute('aria-pressed', safeState.showHeaders ? 'true' : 'false');
    headersBtn.title = safeState.showHeaders
      ? 'Ocultar encabezados de columna'
      : 'Mostrar encabezados de columna';
    _setButtonUiText(headersBtn, safeState.showHeaders ? 'Títulos' : 'Solo contenido');
  }

  const styleBtn = block.querySelector('.table-style-btn');
  if (styleBtn) {
    const isOrdered = safeState.listStyle === 'ol';
    styleBtn.classList.toggle('active', isOrdered);
    styleBtn.setAttribute('aria-pressed', isOrdered ? 'true' : 'false');
    styleBtn.title = isOrdered ? 'Cambiar a viñetas' : 'Cambiar a lista numerada';
    _setButtonUiText(styleBtn, isOrdered ? '1. Numerada' : '• Viñetas');
  }

  const syncBtn = block.querySelector('.table-sync-btn');
  if (syncBtn) {
    syncBtn.classList.toggle('active', safeState.synced);
    syncBtn.setAttribute('aria-pressed', safeState.synced ? 'true' : 'false');
    syncBtn.title = safeState.synced
      ? 'Sincronizado con el documento (clic para independizar)'
      : 'Independiente (clic para sincronizar con el documento)';
    _setButtonUiText(syncBtn, safeState.synced ? 'Sync' : 'Local');
  }

  if (persist) {
    saveTableState(tableId, safeState);
  }
}

function _getAllTableIds() {
  return Array.from(document.querySelectorAll('.table-block')).map((block, idx) => (
    block.dataset.tableId || block.id || ('table-' + (idx + 1))
  ));
}

function updateGlobalTableControlsUi() {
  const g = _getGlobalTableState();
  const ids = _getAllTableIds();
  const syncedCount = ids.filter(id => _getTableState(id).synced !== false).length;

  const statusEl = document.getElementById('global-table-sync-status');
  if (statusEl) {
    statusEl.dataset.uiText = syncedCount + '/' + ids.length + ' sync';
  }
  const resyncBtn = document.getElementById('global-table-resync-btn');
  if (resyncBtn) {
    resyncBtn.hidden = syncedCount === ids.length;
  }

  const vt = document.getElementById('global-table-view-table');
  const vl = document.getElementById('global-table-view-list');
  if (vt) {
    vt.classList.toggle('active', g.view === 'table');
    vt.setAttribute('aria-pressed', g.view === 'table' ? 'true' : 'false');
  }
  if (vl) {
    vl.classList.toggle('active', g.view === 'list');
    vl.setAttribute('aria-pressed', g.view === 'list' ? 'true' : 'false');
  }

  const hb = document.getElementById('global-table-headers-btn');
  if (hb) {
    hb.classList.toggle('active', g.showHeaders !== false);
    hb.setAttribute('aria-pressed', g.showHeaders !== false ? 'true' : 'false');
    _setButtonUiText(hb, g.showHeaders !== false ? 'Con títulos' : 'Solo contenido');
  }

  const su = document.getElementById('global-table-style-ul');
  const so = document.getElementById('global-table-style-ol');
  if (su) {
    su.classList.toggle('active', g.listStyle !== 'ol');
    su.setAttribute('aria-pressed', g.listStyle !== 'ol' ? 'true' : 'false');
  }
  if (so) {
    so.classList.toggle('active', g.listStyle === 'ol');
    so.setAttribute('aria-pressed', g.listStyle === 'ol' ? 'true' : 'false');
  }
}

function _applyParentTablePatch(patch) {
  const g = _getGlobalTableState();
  _tableGlobalState = {
    view: patch.view != null ? (patch.view === 'list' ? 'list' : 'table') : g.view,
    showHeaders: typeof patch.showHeaders === 'boolean' ? patch.showHeaders : g.showHeaders,
    listStyle: patch.listStyle != null ? (patch.listStyle === 'ol' ? 'ol' : 'ul') : g.listStyle
  };
  saveGlobalTableState(_tableGlobalState);

  _getAllTableIds().forEach(id => {
    const cur = _getTableState(id);
    applyTableState(id, {
      view: _tableGlobalState.view,
      showHeaders: _tableGlobalState.showHeaders,
      listStyle: _tableGlobalState.listStyle,
      synced: cur.synced
    }, true);
  });
  updateGlobalTableControlsUi();
}

function _applyChildTablePatch(tableId, patch) {
  const cur = _getTableState(tableId);
  const next = {
    view: patch.view != null ? (patch.view === 'list' ? 'list' : 'table') : cur.view,
    showHeaders: typeof patch.showHeaders === 'boolean' ? patch.showHeaders : cur.showHeaders,
    listStyle: patch.listStyle != null ? (patch.listStyle === 'ol' ? 'ol' : 'ul') : cur.listStyle,
    synced: cur.synced !== false
  };

  if (!next.synced) {
    applyTableState(tableId, next, true);
    updateGlobalTableControlsUi();
    return;
  }

  _tableGlobalState = {
    view: next.view,
    showHeaders: next.showHeaders,
    listStyle: next.listStyle
  };
  saveGlobalTableState(_tableGlobalState);

  _getAllTableIds().forEach(id => {
    const st = _getTableState(id);
    if (id === tableId || st.synced !== false) {
      applyTableState(id, {
        view: patch.view != null ? next.view : st.view,
        showHeaders: typeof patch.showHeaders === 'boolean' ? next.showHeaders : st.showHeaders,
        listStyle: patch.listStyle != null ? next.listStyle : st.listStyle,
        synced: true
      }, true);
    }
  });
  updateGlobalTableControlsUi();
}

function setTableView(tableId, view) {
  _applyChildTablePatch(tableId, { view: view === 'list' ? 'list' : 'table' });
}

function toggleTableListHeaders(tableId) {
  const cur = _getTableState(tableId);
  _applyChildTablePatch(tableId, { showHeaders: !cur.showHeaders });
}

function toggleTableListStyle(tableId) {
  const cur = _getTableState(tableId);
  _applyChildTablePatch(tableId, { listStyle: cur.listStyle === 'ol' ? 'ul' : 'ol' });
}

function toggleTableSync(tableId) {
  const cur = _getTableState(tableId);
  const nextSynced = cur.synced === false;
  if (nextSynced) {
    const g = _getGlobalTableState();
    applyTableState(tableId, {
      view: g.view,
      showHeaders: g.showHeaders,
      listStyle: g.listStyle,
      synced: true
    }, true);
  } else {
    applyTableState(tableId, {
      view: cur.view,
      showHeaders: cur.showHeaders,
      listStyle: cur.listStyle,
      synced: false
    }, true);
  }
  updateGlobalTableControlsUi();
}

function setAllTablesView(view) {
  _applyParentTablePatch({ view: view === 'list' ? 'list' : 'table' });
}

function toggleAllTablesHeaders() {
  const g = _getGlobalTableState();
  _applyParentTablePatch({ showHeaders: g.showHeaders === false });
}

function setAllTablesListStyle(style) {
  _applyParentTablePatch({ listStyle: style === 'ol' ? 'ol' : 'ul' });
}

function resyncAllTables() {
  const g = _getGlobalTableState();
  _getAllTableIds().forEach(id => {
    applyTableState(id, {
      view: g.view,
      showHeaders: g.showHeaders,
      listStyle: g.listStyle,
      synced: true
    }, true);
  });
  updateGlobalTableControlsUi();
}

function closeAllTableCopyMenus() {
  document.querySelectorAll('.table-copy-menu.show').forEach(menu => {
    menu.classList.remove('show');
    const wrapper = menu.closest('.table-copy-wrapper');
    const btn = wrapper ? wrapper.querySelector('.table-copy-btn') : null;
    if (btn) btn.setAttribute('aria-expanded', 'false');
  });
}

function toggleTableCopyMenu(tableId, event) {
  if (event) {
    event.stopPropagation();
  }
  const menu = document.getElementById('table-copy-menu-' + tableId);
  if (!menu) return;
  const isShown = menu.classList.contains('show');
  closeAllTableCopyMenus();
  if (!isShown) {
    menu.classList.add('show');
    const wrapper = menu.closest('.table-copy-wrapper');
    const btn = wrapper ? wrapper.querySelector('.table-copy-btn') : null;
    if (btn) btn.setAttribute('aria-expanded', 'true');
  }
}

function _escapeMarkdownPipeCell(cell) {
  const normalized = String(cell == null ? '' : cell)
    .replace(/\r\n|\r|\n/g, '<br>')
    .trim();
  if (!normalized) return '';

  let out = '';
  let i = 0;
  let inCodeTicks = 0;
  const n = normalized.length;

  while (i < n) {
    const ch = normalized[i];
    if (ch === '`') {
      let tickEnd = i;
      while (tickEnd < n && normalized[tickEnd] === '`') tickEnd++;
      const tickLen = tickEnd - i;
      if (inCodeTicks === 0) {
        const rest = normalized.slice(tickEnd);
        const closeRe = new RegExp('(?<!`)' + '`'.repeat(tickLen) + '(?!`)');
        if (closeRe.test(rest)) {
          inCodeTicks = tickLen;
        }
      } else if (tickLen === inCodeTicks) {
        inCodeTicks = 0;
      }
      out += normalized.slice(i, tickEnd);
      i = tickEnd;
      continue;
    }

    if (ch === '\\' && i + 1 < n) {
      out += ch + normalized[i + 1];
      i += 2;
      continue;
    }

    if (ch === '|' && inCodeTicks === 0) {
      out += '\\|';
      i += 1;
      continue;
    }

    out += ch;
    i += 1;
  }

  return out;
}

function buildMarkdownTable(raw) {
  const headers = raw.headers || [];
  const rows = raw.rows || [];
  const alignments = raw.alignments || [];
  const colCount = Math.max(
    headers.length,
    rows.reduce((max, r) => Math.max(max, r.length), 0)
  );
  if (colCount === 0) return '';

  const padRow = (arr) => {
    const out = [];
    for (let c = 0; c < colCount; c++) {
      out.push(_escapeMarkdownPipeCell(c < arr.length ? arr[c] : ''));
    }
    return '| ' + out.join(' | ') + ' |';
  };

  const sepCells = [];
  for (let c = 0; c < colCount; c++) {
    const a = alignments[c] || '';
    if (a === 'center') sepCells.push(':---:');
    else if (a === 'right') sepCells.push('---:');
    else if (a === 'left') sepCells.push(':---');
    else sepCells.push('---');
  }

  const lines = [padRow(headers), '| ' + sepCells.join(' | ') + ' |'];
  rows.forEach(r => lines.push(padRow(r)));
  return lines.join('\n');
}

function _stripMarkdownToPlain(text) {
  let s = String(text == null ? '' : text);
  const codeTokens = [];
  s = s.replace(/(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)/g, (m, ticks, content) => {
    const normalized = (ticks.length > 1 && content.length >= 2 && content.startsWith(' ') && content.endsWith(' ') && content.trim())
      ? content.slice(1, -1)
      : content;
    codeTokens.push(normalized);
    return '\x00TXTCODE' + (codeTokens.length - 1) + '\x00';
  });

  s = s.replace(/<br\s*\/?>/gi, '\n');
  s = s.replace(/!\[([^\]]*)\]\([^)\n]+\)/g, '$1');
  s = s.replace(/\[([^\]]+)\]\([^)\n]+\)/g, '$1');
  s = s.replace(/\[\[kbd:([^\]]+)\]\]/g, '$1');
  s = s.replace(/<(https?:\/\/[^>\s]+)>/g, '$1');
  s = s.replace(/<(mailto:[^>\s]+)>/g, '$1');
  s = s.replace(/\\\|/g, '|');
  s = s.replace(/\*\*\*(?!\s)(.+?)(?<!\s)\*\*\*/g, '$1');
  s = s.replace(/\*\*(?!\s)(.+?)(?<!\s)\*\*/g, '$1');
  s = s.replace(/(?<!\\)(?<!\w)__(?!_)(?!\s)(.+?)(?<!\s)(?<!\\)(?<!_)__(?!\w)/g, '$1');
  s = s.replace(/(?<!\*)\*(?!\*)(?!\s)(.+?)(?<!\s)(?<!\*)\*(?!\*)/g, '$1');
  s = s.replace(/(?<!\\)(?<!\w)_(?!_)(?!\s)(.+?)(?<!\s)(?<!\\)(?<!_)_(?!\w)/g, '$1');
  s = s.replace(/~~(.*?)~~/g, '$1');

  for (let i = 0; i < codeTokens.length; i++) {
    s = s.replace('\x00TXTCODE' + i + '\x00', codeTokens[i]);
  }
  return s.split('\n').map(line => line.replace(/[ \t]+/g, ' ').trim()).join('\n').trim();
}

function extractCellPlainText(td, rawCellMd) {
  if (!td) return _stripMarkdownToPlain(rawCellMd || '');
  if (td.querySelector('.math-inline, .math-block, mjx-container')) {
    return _stripMarkdownToPlain(rawCellMd || '');
  }
  const clone = td.cloneNode(true);
  clone.querySelectorAll('br').forEach(br => br.replaceWith(document.createTextNode('\n')));
  return (clone.textContent || '')
    .split('\n')
    .map(line => line.replace(/[ \t]+/g, ' ').trim())
    .join('\n')
    .trim();
}

function _escapeTsvCell(val) {
  const s = String(val == null ? '' : val);
  if (/[\t\r\n"]/.test(s)) {
    return '"' + s.replace(/"/g, '""') + '"';
  }
  return s;
}

function buildExcelTsv(block, raw) {
  const tableEl = block ? block.querySelector('.table-container table') : null;
  const ths = tableEl ? Array.from(tableEl.querySelectorAll('thead tr th')) : [];
  const trs = tableEl ? Array.from(tableEl.querySelectorAll('tbody tr')) : [];
  const rawHeaders = raw.headers || [];
  const rawRows = raw.rows || [];
  const colCount = Math.max(
    rawHeaders.length,
    ths.length,
    rawRows.reduce((max, r) => Math.max(max, r.length), 0)
  );
  if (colCount === 0) return '';

  const lines = [];
  const headerOut = [];
  for (let c = 0; c < colCount; c++) {
    headerOut.push(_escapeTsvCell(extractCellPlainText(ths[c], rawHeaders[c])));
  }
  lines.push(headerOut.join('\t'));

  const rowCount = Math.max(rawRows.length, trs.length);
  for (let r = 0; r < rowCount; r++) {
    const tds = trs[r] ? Array.from(trs[r].querySelectorAll('td')) : [];
    const rRaw = rawRows[r] || [];
    const rowOut = [];
    for (let c = 0; c < colCount; c++) {
      rowOut.push(_escapeTsvCell(extractCellPlainText(tds[c], rRaw[c])));
    }
    lines.push(rowOut.join('\t'));
  }

  return lines.join('\n');
}

function _escapeHtmlText(str) {
  return String(str == null ? '' : str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;');
}

function _escapeHtmlAttr(str) {
  return _escapeHtmlText(str).replace(/"/g, '&quot;');
}

function _extractRawMathTokens(rawCellMd) {
  const tokens = [];
  const src = String(rawCellMd || '');
  const re = /\$\$[\s\S]*?\$\$|\\\[[\s\S]*?\\\]|\\\([\s\S]*?\\\)|(?<!\\)\$(?!\s)[^\$\n\|]+?(?<!\s)(?<!\\)\$/g;
  let m;
  while ((m = re.exec(src)) !== null) {
    tokens.push(m[0]);
  }
  return tokens;
}

function _serializeCleanCellHtml(node, mathState) {
  if (!node) return '';
  if (node.nodeType === Node.TEXT_NODE) {
    return _escapeHtmlText(node.nodeValue || '');
  }
  if (node.nodeType !== Node.ELEMENT_NODE) return '';

  const tag = node.tagName.toLowerCase();
  if (tag === 'mjx-container' || tag === 'mjx-assistive-mml' || tag === 'svg' || tag === 'script' || tag === 'style') {
    return '';
  }

  if (node.classList && (node.classList.contains('math-inline') || node.classList.contains('math-block'))) {
    const rawMath = mathState && mathState.idx < mathState.tokens.length
      ? mathState.tokens[mathState.idx++]
      : (node.textContent || '');
    return _escapeHtmlText(rawMath);
  }

  if (node.classList && node.classList.contains('badge')) {
    return '<strong>[' + _escapeHtmlText((node.textContent || '').trim()) + ']</strong>';
  }

  if (tag === 'br') return '<br>';
  if (tag === 'img') {
    const src = node.getAttribute('src') || '';
    const alt = node.getAttribute('alt') || '';
    return src ? '<img src="' + _escapeHtmlAttr(src) + '" alt="' + _escapeHtmlAttr(alt) + '">' : _escapeHtmlText(alt);
  }

  let inner = '';
  for (let child = node.firstChild; child; child = child.nextSibling) {
    inner += _serializeCleanCellHtml(child, mathState);
  }

  if (tag === 'a') {
    const href = node.getAttribute('href') || '';
    if (href) {
      return '<a href="' + _escapeHtmlAttr(href) + '">' + inner + '</a>';
    }
    return inner;
  }

  const allowedTags = {
    strong: 'strong',
    b: 'strong',
    em: 'em',
    i: 'em',
    code: 'code',
    del: 'del',
    s: 'del',
    kbd: 'kbd'
  };
  if (Object.prototype.hasOwnProperty.call(allowedTags, tag)) {
    const outTag = allowedTags[tag];
    return '<' + outTag + '>' + inner + '</' + outTag + '>';
  }

  return inner;
}

function buildNotionHtmlTable(block, raw) {
  const tableEl = block ? block.querySelector('.table-container table') : null;
  if (!tableEl) return '';

  const ths = Array.from(tableEl.querySelectorAll('thead tr th'));
  const trs = Array.from(tableEl.querySelectorAll('tbody tr'));
  const rawHeaders = raw.headers || [];
  const rawRows = raw.rows || [];
  const colCount = Math.max(
    ths.length,
    rawHeaders.length,
    rawRows.reduce((max, r) => Math.max(max, r.length), 0)
  );
  if (colCount === 0) return '';

  const renderCell = (el, rawMd) => {
    if (!el) return _escapeHtmlText(rawMd || '');
    const mathState = { tokens: _extractRawMathTokens(rawMd), idx: 0 };
    let out = '';
    for (let child = el.firstChild; child; child = child.nextSibling) {
      out += _serializeCleanCellHtml(child, mathState);
    }
    return out;
  };

  let html = '<table><thead><tr>';
  for (let c = 0; c < colCount; c++) {
    html += '<th>' + renderCell(ths[c], rawHeaders[c]) + '</th>';
  }
  html += '</tr></thead><tbody>';

  const rowCount = Math.max(trs.length, rawRows.length);
  for (let r = 0; r < rowCount; r++) {
    const tds = trs[r] ? Array.from(trs[r].querySelectorAll('td')) : [];
    const rRaw = rawRows[r] || [];
    html += '<tr>';
    for (let c = 0; c < colCount; c++) {
      html += '<td>' + renderCell(tds[c], rRaw[c]) + '</td>';
    }
    html += '</tr>';
  }
  html += '</tbody></table>';
  return html;
}

function _formatMarkdownHeaderLabel(headerMd) {
  const h = String(headerMd == null ? '' : headerMd).trim().replace(/:\s*$/, '');
  if (!h) return '';
  if (h.startsWith('**') && h.endsWith('**') && h.length > 4) {
    return h.slice(0, -2) + ':**';
  }
  return '**' + h + ':**';
}

function buildMarkdownList(raw, state) {
  const headers = raw.headers || [];
  const rows = raw.rows || [];
  const showHeaders = !state || state.showHeaders !== false;
  const isOrdered = !!(state && state.listStyle === 'ol');
  const colCount = Math.max(
    headers.length,
    rows.reduce((max, r) => Math.max(max, r.length), 0)
  );
  if (rows.length === 0 || colCount === 0) return '';

  const lines = [];
  rows.forEach((row, rIdx) => {
    const prefix = isOrdered ? (rIdx + 1) + '. ' : '- ';
    const subIndent = ' '.repeat(prefix.length);
    const primaryHeader = showHeaders ? _formatMarkdownHeaderLabel(headers[0]) : '';
    const primaryVal = String(row[0] == null ? '' : row[0]).trim();

    if (primaryHeader) {
      lines.push(prefix + primaryHeader + ' ' + (primaryVal || '—'));
    } else {
      lines.push(prefix + (primaryVal || ('Fila ' + (rIdx + 1))));
    }

    for (let c = 1; c < colCount; c++) {
      const val = String(row[c] == null ? '' : row[c]).trim();
      if (!val) continue;
      const subHeader = showHeaders ? _formatMarkdownHeaderLabel(headers[c]) : '';
      if (subHeader) {
        lines.push(subIndent + '- ' + subHeader + ' ' + val);
      } else {
        lines.push(subIndent + '- ' + val);
      }
    }
  });

  return lines.join('\n');
}

function _execCommandCopyFallback(plainText, htmlText) {
  return new Promise((resolve, reject) => {
    const onCopy = (e) => {
      if (e.clipboardData) {
        e.clipboardData.setData('text/plain', plainText);
        if (htmlText) {
          e.clipboardData.setData('text/html', htmlText);
        }
        e.preventDefault();
      }
    };

    let tmp = null;
    try {
      document.addEventListener('copy', onCopy, true);
      tmp = document.createElement('textarea');
      tmp.value = plainText || ' ';
      tmp.setAttribute('readonly', '');
      tmp.style.position = 'fixed';
      tmp.style.top = '-9999px';
      tmp.style.left = '-9999px';
      tmp.style.opacity = '0';
      document.body.appendChild(tmp);
      tmp.focus();
      tmp.select();
      const ok = document.execCommand('copy');
      document.removeEventListener('copy', onCopy, true);
      document.body.removeChild(tmp);
      if (ok) resolve();
      else reject(new Error('execCommand copy returned false'));
    } catch (err) {
      document.removeEventListener('copy', onCopy, true);
      if (tmp && tmp.parentNode) tmp.parentNode.removeChild(tmp);
      reject(err);
    }
  });
}

function writeToClipboard(plainText, htmlText) {
  if (htmlText && navigator.clipboard && typeof navigator.clipboard.write === 'function' && typeof ClipboardItem === 'function') {
    try {
      const item = new ClipboardItem({
        'text/html': new Blob([htmlText], { type: 'text/html' }),
        'text/plain': new Blob([plainText], { type: 'text/plain' })
      });
      return navigator.clipboard.write([item]).catch(() => _execCommandCopyFallback(plainText, htmlText));
    } catch (e) {
      return _execCommandCopyFallback(plainText, htmlText);
    }
  }

  if (!htmlText && navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
    return navigator.clipboard.writeText(plainText).catch(() => _execCommandCopyFallback(plainText, null));
  }

  return _execCommandCopyFallback(plainText, htmlText);
}

function _flashTableCopyFeedback(block, tableId, feedbackText) {
  const btn = block ? block.querySelector('.table-copy-btn') : null;
  if (!btn) return;
  const label = btn.querySelector('.ui-text');
  btn.classList.add('copied');
  if (label) {
    label.dataset.uiText = feedbackText;
  }
  if (_tableCopyTimers[tableId]) {
    clearTimeout(_tableCopyTimers[tableId]);
  }
  _tableCopyTimers[tableId] = setTimeout(() => {
    btn.classList.remove('copied');
    if (label) {
      label.dataset.uiText = 'Copiar';
    }
    delete _tableCopyTimers[tableId];
  }, 2000);
}

function copyTableAs(tableId, format) {
  closeAllTableCopyMenus();
  const block = document.getElementById(tableId);
  if (!block) return;

  const raw = parseRawTableData(block);
  const state = _getTableState(tableId);
  let plainText = '';
  let htmlText = null;
  let feedback = '✓ Copiado';

  if (format === 'markdown') {
    plainText = buildMarkdownTable(raw);
    feedback = '✓ Markdown';
  } else if (format === 'excel') {
    plainText = buildExcelTsv(block, raw);
    feedback = '✓ Excel';
  } else if (format === 'notion') {
    plainText = buildMarkdownTable(raw);
    htmlText = buildNotionHtmlTable(block, raw);
    feedback = '✓ Notion';
  } else if (format === 'list') {
    plainText = buildMarkdownList(raw, state);
    feedback = '✓ Lista';
  } else {
    plainText = buildMarkdownTable(raw);
  }

  writeToClipboard(plainText, htmlText)
    .then(() => {
      _flashTableCopyFeedback(block, tableId, feedback);
    })
    .catch(err => {
      console.error('Error copiando tabla:', err);
    });
}

function initTableBlocks() {
  const blocks = Array.from(document.querySelectorAll('.table-block'));
  const total = blocks.length;
  blocks.forEach((block, idx) => {
    const tableId = block.dataset.tableId || block.id || ('table-' + (idx + 1));
    if (!block.id) block.id = tableId;
    if (!block.dataset.tableId) block.dataset.tableId = tableId;
    if (total > 1) {
      const titleLabel = block.querySelector('.table-title > .ui-text');
      if (titleLabel) {
        titleLabel.dataset.uiText = 'Tabla ' + (idx + 1) + '/' + total;
      }
    }
    const state = loadTableState(tableId);
    applyTableState(tableId, state, false);
  });
  updateGlobalTableControlsUi();
}

document.addEventListener('click', closeAllTableCopyMenus);
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') closeAllTableCopyMenus();
});

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', initTableBlocks);
} else {
  initTableBlocks();
}
