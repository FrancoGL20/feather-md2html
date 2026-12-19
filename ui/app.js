let currentConfig = {
  root_dir: '',
  auto_open: true,
  on_convert_action: 'none',
  close_on_convert: false,
  read_code_aloud: false,
  toc_max_level: 4,
  toc_collapsed: false,
  output_font_size: 'md',
  wide_mode: false,
  auto_cleanup_enabled: false,
  max_library_size_mb: 100,
  cleanup_margin_mb: 5
};
let currentLibraryStats = { doc_count: 0, total_bytes: 0, total_mb: 0, total_size_label: '0 KB' };
let activeTab = 'text';
let selectedFilePath = '';
let lastGeneratedResult = null;
let configMutationSeq = 0;
let pendingConfigSaves = 0;
let configSaveQueue = Promise.resolve();
let loadConfigInFlight = null;
let shutdownNotified = false;

function showToast(msg) {
  const t = document.getElementById('toast');
  t.textContent = msg;
  t.classList.add('show');
  setTimeout(() => t.classList.remove('show'), 2200);
}

async function fetchWithRetry(url, options = {}, retries = 2, delayMs = 350, timeoutMs = 8000) {
  let lastErr;
  for (let i = 0; i < retries; i++) {
    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), timeoutMs);
    try {
      const fetchOptions = { ...options, signal: controller.signal };
      const res = await fetch(url, fetchOptions);
      clearTimeout(timeoutId);
      return res;
    } catch (err) {
      clearTimeout(timeoutId);
      lastErr = err;
      console.warn(`[App] Intento ${i + 1}/${retries} para ${url} falló:`, err);
      if (i < retries - 1) {
        await new Promise(r => setTimeout(r, delayMs));
      }
    }
  }
  throw lastErr;
}

function formatCompactPath(fullPath) {
  if (!fullPath) return 'Cargando...';
  const normalized = String(fullPath).replace(/\//g, '\\');
  const parts = normalized.split('\\').filter(Boolean);
  if (parts.length > 1) {
    return `...\\${parts[parts.length - 1]}`;
  }
  return normalized;
}

function renderRootDir(rootDir) {
  const dirEl = document.getElementById('currentDirPath');
  if (!dirEl) return;
  dirEl.textContent = formatCompactPath(rootDir);
  dirEl.title = rootDir || '';
  if (dirEl.parentElement) {
    dirEl.parentElement.title = rootDir || '';
  }
}

function applyConfigToControls(data) {
  currentConfig = data;
  renderRootDir(data.root_dir);
  document.getElementById('autoOpenToggle').checked = !!data.auto_open;
  const actionSelect = document.getElementById('onConvertActionSelect');
  if (actionSelect && document.activeElement !== actionSelect) {
    actionSelect.value = data.on_convert_action || (data.close_on_convert ? 'close' : 'none');
  }
  const readCodeToggle = document.getElementById('readCodeAloudToggle');
  if (readCodeToggle) {
    readCodeToggle.checked = !!data.read_code_aloud;
  }
  const tocLevelSelect = document.getElementById('tocMaxLevelSelect');
  if (tocLevelSelect && document.activeElement !== tocLevelSelect) {
    tocLevelSelect.value = String(data.toc_max_level ?? 4);
  }
  const tocCollapsedToggle = document.getElementById('tocCollapsedToggle');
  if (tocCollapsedToggle) {
    tocCollapsedToggle.checked = !!data.toc_collapsed;
  }
  const fontSizeSelect = document.getElementById('outputFontSizeSelect');
  if (fontSizeSelect && document.activeElement !== fontSizeSelect) {
    fontSizeSelect.value = String(data.output_font_size || 'md');
  }
  const wideModeToggle = document.getElementById('wideModeToggle');
  if (wideModeToggle) {
    wideModeToggle.checked = !!data.wide_mode;
  }
  const autoCleanupToggle = document.getElementById('autoCleanupToggle');
  if (autoCleanupToggle) {
    autoCleanupToggle.checked = !!data.auto_cleanup_enabled;
  }
  const maxSizeInput = document.getElementById('maxSizeMbInput');
  if (maxSizeInput && document.activeElement !== maxSizeInput) {
    maxSizeInput.value = data.max_library_size_mb ?? 100;
  }
  const marginInput = document.getElementById('cleanupMarginMbInput');
  if (marginInput && document.activeElement !== marginInput) {
    marginInput.value = data.cleanup_margin_mb ?? 5;
  }
  updateStorageHint();
}

function postConfigPatch(patch) {
  configMutationSeq += 1;
  pendingConfigSaves += 1;
  const task = configSaveQueue.then(async () => {
    try {
      const res = await fetch('/api/config', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(patch)
      });
      if (!res.ok) {
        throw new Error(`HTTP ${res.status}`);
      }
      const updated = await res.json();
      currentConfig = updated;
      return updated;
    } finally {
      pendingConfigSaves = Math.max(0, pendingConfigSaves - 1);
    }
  });
  configSaveQueue = task.catch(() => {});
  return task;
}

function loadConfig() {
  if (loadConfigInFlight) {
    return loadConfigInFlight;
  }
  const startSeq = configMutationSeq;
  loadConfigInFlight = (async () => {
    try {
      const res = await fetchWithRetry('/api/config');
      const data = await res.json();
      if (pendingConfigSaves === 0 && configMutationSeq === startSeq) {
        applyConfigToControls(data);
      } else {
        currentConfig = {
          ...currentConfig,
          recent_conversions: data.recent_conversions || currentConfig.recent_conversions || []
        };
      }
      renderRecentList(data.recent_conversions || []);
      loadLibraryStats();
    } catch (err) {
      console.error('Error cargando configuración:', err);
    } finally {
      loadConfigInFlight = null;
    }
  })();
  return loadConfigInFlight;
}

async function loadLibraryStats() {
  try {
    const res = await fetchWithRetry('/api/library-stats');
    if (!res.ok) return;
    currentLibraryStats = await res.json();
    renderLibraryStats();
  } catch (err) {
    console.warn('No se pudieron cargar estadísticas de biblioteca:', err);
  }
}

function renderLibraryStats() {
  const badge = document.getElementById('libraryUsageBadge');
  if (!badge) return;
  const label = currentLibraryStats.total_size_label || '0 KB';
  const count = currentLibraryStats.doc_count ?? 0;
  badge.textContent = `${label} · ${count}`;
  const maxMb = Number(currentConfig.max_library_size_mb || 100);
  const maxBytes = maxMb * 1024 * 1024;
  const isOver = (currentLibraryStats.total_bytes || 0) > maxBytes;
  badge.classList.toggle('over-limit', isOver);
  badge.title = isOver
    ? `Supera el límite de ${maxMb} MB (${count} documentos HTML)`
    : `${count} documentos HTML en la carpeta de salida`;
}

function updateStorageHint() {
  const maxEl = document.getElementById('maxSizeMbInput');
  const marginEl = document.getElementById('cleanupMarginMbInput');
  const hintEl = document.getElementById('storageTargetHint');
  if (!maxEl || !marginEl || !hintEl) return;

  const rawMax = parseInt(maxEl.value, 10);
  const safeMax = Number.isFinite(rawMax) ? Math.max(1, Math.min(102400, rawMax)) : 100;
  const rawMargin = parseInt(marginEl.value, 10);
  const safeMargin = Number.isFinite(rawMargin)
    ? Math.max(0, Math.min(rawMargin, Math.max(0, safeMax - 1)))
    : Math.min(5, Math.max(0, safeMax - 1));
  const targetMb = Math.max(1, safeMax - safeMargin);
  hintEl.textContent = `Al pasar de ${safeMax} MB, baja a ≤ ${targetMb} MB`;
}

function formatRecentTimestamp(ts) {
  if (!ts) return '';
  const raw = String(ts).trim();
  const match = raw.match(/^(\d{2})\/(\d{2})\/(\d{4})\s+(\d{1,2}):(\d{2})\s*(AM|PM)$/i);
  if (!match) return raw;

  const [, dd, mm, yyyy, hhStr, min, ampm] = match;
  const now = new Date();
  const todayDd = String(now.getDate()).padStart(2, '0');
  const todayMm = String(now.getMonth() + 1).padStart(2, '0');
  const todayYyyy = String(now.getFullYear());

  if (dd === todayDd && mm === todayMm && yyyy === todayYyyy) {
    let hh = parseInt(hhStr, 10);
    const upper = ampm.toUpperCase();
    if (upper === 'PM' && hh !== 12) hh += 12;
    if (upper === 'AM' && hh === 12) hh = 0;
    return `${String(hh).padStart(2, '0')}:${min}`;
  }
  return `${dd}/${mm}`;
}

function renderRecentList(list) {
  const el = document.getElementById('recentList');
  const countEl = document.getElementById('recentCount');
  if (countEl) {
    countEl.textContent = list && list.length > 0 ? `(${list.length})` : '';
  }
  if (!list || list.length === 0) {
    el.innerHTML = `
      <div class="recent-empty">
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="var(--text-faint)" stroke-width="1.6"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/></svg>
        <div style="font-weight: 550; color: var(--text);">Sin documentos recientes</div>
        <div style="font-size: 11px; color: var(--text-faint);">Tus conversiones aparecerán aquí.</div>
      </div>`;
    return;
  }
  el.innerHTML = list.map(item => {
    const title = item.title || item.filename || 'Documento';
    const metaTooltip = [title, item.timestamp, item.filename].filter(Boolean).join(' · ');
    const shortTime = formatRecentTimestamp(item.timestamp);
    return `
    <div class="recent-item" title="${escapeHtml(metaTooltip)}">
      <span class="recent-item-title">${escapeHtml(title)}</span>
      <span class="recent-item-time">${escapeHtml(shortTime)}</span>
      <div class="recent-actions-group">
        <button type="button" class="row-icon-btn" onclick="openUrl('${escapeAttr(item.file_url)}')" title="Abrir en el navegador" aria-label="Abrir documento">
          <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9"><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/><polyline points="15 3 21 3 21 9"/><line x1="10" y1="14" x2="21" y2="3"/></svg>
        </button>
        <button type="button" class="row-icon-btn" onclick="copyText('${escapeAttr(item.file_url)}', 'Enlace copiado al portapapeles')" title="Copiar enlace" aria-label="Copiar enlace">
          <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9"><rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>
        </button>
        <button type="button" class="row-icon-btn btn-delete" onclick="deleteRecentDoc('${escapeAttr(item.filename)}', '${escapeAttr(item.file_path)}', '${escapeAttr(title)}')" title="Eliminar documento y borrar archivo HTML" aria-label="Eliminar documento">
          <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9"><polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/></svg>
        </button>
      </div>
    </div>
  `;
  }).join('');
}

function escapeHtml(str) {
  return (str || '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

function escapeAttr(str) {
  return (str || '').replace(/\\/g, '\\\\').replace(/'/g, "\\'").replace(/"/g, '&quot;');
}

async function deleteRecentDoc(filename, filePath, docTitle) {
  const displayName = docTitle || filename || 'este documento';
  const confirmed = window.confirm(`¿Estás seguro de que deseas eliminar este documento?\n\n"${displayName}"\n\nEsta acción borrará permanentemente el archivo HTML del disco y lo quitará del historial.`);
  if (!confirmed) return;

  try {
    const res = await fetch('/api/delete-document', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ filename: filename, file_path: filePath })
    });
    const data = await res.json();
    if (data.success) {
      showToast('Documento eliminado correctamente');
      currentConfig.recent_conversions = data.recent_conversions || [];
      renderRecentList(currentConfig.recent_conversions);
      loadLibraryStats();
      if (lastGeneratedResult && (lastGeneratedResult.filename === filename || lastGeneratedResult.file_path === filePath)) {
        document.getElementById('resultCard').style.display = 'none';
        lastGeneratedResult = null;
      }
    } else {
      showToast('Error: ' + (data.error || 'No se pudo eliminar'));
    }
  } catch (err) {
    console.error('Error al eliminar:', err);
    showToast('Error de comunicación al eliminar documento');
  }
}

function updateHeroButtons() {
  const pasteBtn = document.getElementById('pasteAndConvertBtn');
  const convertBtn = document.getElementById('convertBtn');
  if (!pasteBtn || !convertBtn) return;

  const iconBolt = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/></svg>';

  if (activeTab === 'file') {
    pasteBtn.onclick = performConversion;
    pasteBtn.title = "Convierte el archivo seleccionado a documento HTML";
    const mainLabel = pasteBtn.querySelector('.btn-hero-main-label');
    if (mainLabel) {
      mainLabel.innerHTML = `${iconBolt}<span>Convertir Archivo</span>`;
    }
    const subLabel = pasteBtn.querySelector('.btn-hero-sub-label');
    if (subLabel) {
      subLabel.textContent = ".md seleccionado";
    }

    convertBtn.onclick = pasteAndConvert;
    convertBtn.title = "Pega el portapapeles y compila a HTML";
    const secMainLabel = convertBtn.querySelector('.btn-hero-main-label');
    if (secMainLabel) {
      secMainLabel.innerHTML = `<span>Pegar y Convertir</span>`;
    }
    const secSubLabel = convertBtn.querySelector('.btn-hero-sub-label');
    if (secSubLabel) {
      secSubLabel.textContent = "Ctrl+Shift+V";
    }
  } else {
    pasteBtn.onclick = pasteAndConvert;
    pasteBtn.title = "Pega el portapapeles y compila a HTML en un solo clic (Ctrl+Shift+V)";
    const mainLabel = pasteBtn.querySelector('.btn-hero-main-label');
    if (mainLabel) {
      mainLabel.innerHTML = `${iconBolt}<span>Pegar y Convertir</span>`;
    }
    const subLabel = pasteBtn.querySelector('.btn-hero-sub-label');
    if (subLabel) {
      subLabel.textContent = "Ctrl+Shift+V";
    }

    convertBtn.onclick = performConversion;
    convertBtn.title = "Convierte el texto actual";
    const secMainLabel = convertBtn.querySelector('.btn-hero-main-label');
    if (secMainLabel) {
      secMainLabel.innerHTML = `<span>Convertir Actual</span>`;
    }
    const secSubLabel = convertBtn.querySelector('.btn-hero-sub-label');
    if (secSubLabel) {
      secSubLabel.textContent = "Ctrl+Enter";
    }
  }
}

function switchTab(tab) {
  activeTab = tab;
  document.getElementById('tabTextBtn').classList.toggle('active', tab === 'text');
  document.getElementById('tabFileBtn').classList.toggle('active', tab === 'file');
  document.getElementById('tabTextContent').classList.toggle('active', tab === 'text');
  document.getElementById('tabFileContent').classList.toggle('active', tab === 'file');
  updateHeroButtons();
}

async function toggleAutoOpen() {
  const isChecked = document.getElementById('autoOpenToggle').checked;
  currentConfig.auto_open = isChecked;
  try {
    await postConfigPatch({ auto_open: isChecked });
    showToast(isChecked ? 'Abrir automáticamente: ACTIVADO' : 'Abrir automáticamente: DESACTIVADO');
  } catch (err) {
    console.error('Error guardando apertura automática:', err);
    showToast('No se pudo guardar la configuración de apertura automática');
  }
}

async function saveOnConvertAction() {
  const sel = document.getElementById('onConvertActionSelect');
  if (!sel) return;
  const rawVal = sel.value;
  const safeVal = (rawVal === 'minimize' || rawVal === 'close') ? rawVal : 'none';
  currentConfig.on_convert_action = safeVal;
  currentConfig.close_on_convert = safeVal === 'close';
  try {
    const updated = await postConfigPatch({ on_convert_action: safeVal });
    const finalVal = updated.on_convert_action || safeVal;
    sel.value = finalVal;
    const labels = {
      none: 'Al convertir: No cerrar ventana',
      minimize: 'Al convertir: Minimizar ventana',
      close: 'Al convertir: Cerrar ventana'
    };
    showToast(labels[finalVal] || labels.none);
  } catch (err) {
    console.error('Error guardando acción al convertir:', err);
    showToast('No se pudo guardar la acción al convertir');
  }
}

async function toggleTocCollapsedDefault() {
  const toggle = document.getElementById('tocCollapsedToggle');
  if (!toggle) return;
  const isChecked = toggle.checked;
  currentConfig.toc_collapsed = isChecked;
  try {
    await postConfigPatch({ toc_collapsed: isChecked });
    showToast(isChecked ? 'Iniciar índice comprimido: ACTIVADO' : 'Iniciar índice comprimido: DESACTIVADO');
  } catch (err) {
    console.error('Error guardando estado inicial del índice:', err);
    showToast('No se pudo guardar el estado inicial del índice');
  }
}

async function toggleReadCodeAloud() {
  const isChecked = document.getElementById('readCodeAloudToggle').checked;
  currentConfig.read_code_aloud = isChecked;
  try {
    await postConfigPatch({ read_code_aloud: isChecked });
    showToast(isChecked ? 'Hacer código legible al leer: ACTIVADO' : 'Hacer código legible al leer: DESACTIVADO');
  } catch (err) {
    console.error('Error guardando lectura de código:', err);
    showToast('No se pudo guardar la configuración de lectura en voz alta');
  }
}

async function saveTocMaxLevel() {
  const sel = document.getElementById('tocMaxLevelSelect');
  if (!sel) return;
  const levelVal = parseInt(sel.value, 10);
  const safeLevel = Number.isFinite(levelVal) ? levelVal : 4;
  currentConfig.toc_max_level = safeLevel;
  try {
    const updated = await postConfigPatch({ toc_max_level: safeLevel });
    sel.value = String(updated.toc_max_level ?? safeLevel);
    showToast(`Índice configurado: H1–H${sel.value}`);
  } catch (err) {
    console.error('Error guardando niveles del índice:', err);
    showToast('No se pudo guardar la configuración del índice');
  }
}

async function saveOutputFontSize() {
  const sel = document.getElementById('outputFontSizeSelect');
  if (!sel) return;
  const sizeVal = sel.value || 'md';
  currentConfig.output_font_size = sizeVal;
  try {
    const updated = await postConfigPatch({ output_font_size: sizeVal });
    sel.value = String(updated.output_font_size || sizeVal);
    const labels = { xs: 'XS', sm: 'S', md: 'M', lg: 'L', xl: 'XL' };
    showToast(`Tamaño de texto: ${labels[sel.value] || sel.value.toUpperCase()}`);
  } catch (err) {
    console.error('Error guardando tamaño de texto:', err);
    showToast('No se pudo guardar el tamaño de texto');
  }
}

async function toggleWideModeDefault() {
  const toggle = document.getElementById('wideModeToggle');
  if (!toggle) return;
  const isChecked = toggle.checked;
  currentConfig.wide_mode = isChecked;
  try {
    await postConfigPatch({ wide_mode: isChecked });
    showToast(isChecked ? 'Ancho completo por defecto: ACTIVADO' : 'Ancho completo por defecto: DESACTIVADO');
  } catch (err) {
    console.error('Error guardando modo ancho:', err);
    showToast('No se pudo guardar el modo de ancho');
  }
}

async function toggleAutoCleanup() {
  const isChecked = document.getElementById('autoCleanupToggle').checked;
  currentConfig.auto_cleanup_enabled = isChecked;
  try {
    await postConfigPatch({ auto_cleanup_enabled: isChecked });
    showToast(isChecked ? 'Limpieza automática: ACTIVADA' : 'Limpieza automática: DESACTIVADA');
  } catch (err) {
    console.error('Error guardando limpieza automática:', err);
    showToast('No se pudo guardar la configuración de limpieza automática');
  }
}

async function saveRetentionSettings() {
  const maxEl = document.getElementById('maxSizeMbInput');
  const marginEl = document.getElementById('cleanupMarginMbInput');
  if (!maxEl || !marginEl) return;

  const maxVal = parseInt(maxEl.value, 10);
  const marginVal = parseInt(marginEl.value, 10);
  const payload = {
    max_library_size_mb: Number.isFinite(maxVal) ? maxVal : (currentConfig.max_library_size_mb ?? 100),
    cleanup_margin_mb: Number.isFinite(marginVal) ? marginVal : (currentConfig.cleanup_margin_mb ?? 5)
  };

  try {
    const updated = await postConfigPatch(payload);
    maxEl.value = updated.max_library_size_mb;
    marginEl.value = updated.cleanup_margin_mb;
    updateStorageHint();
    renderLibraryStats();
    showToast(`Límite guardado: ${updated.max_library_size_mb} MB (margen ${updated.cleanup_margin_mb} MB)`);
  } catch (err) {
    console.error('Error guardando límites de almacenamiento:', err);
    showToast('No se pudo guardar el límite de almacenamiento');
  }
}

async function runManualCleanup() {
  const maxEl = document.getElementById('maxSizeMbInput');
  const marginEl = document.getElementById('cleanupMarginMbInput');
  const maxVal = maxEl ? parseInt(maxEl.value, 10) : currentConfig.max_library_size_mb;
  const marginVal = marginEl ? parseInt(marginEl.value, 10) : currentConfig.cleanup_margin_mb;

  try {
    const previewRes = await fetch('/api/cleanup-library', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        dry_run: true,
        max_library_size_mb: Number.isFinite(maxVal) ? maxVal : currentConfig.max_library_size_mb,
        cleanup_margin_mb: Number.isFinite(marginVal) ? marginVal : currentConfig.cleanup_margin_mb
      })
    });
    const preview = await previewRes.json();
    if (!previewRes.ok) {
      showToast('Error: ' + (preview.error || 'No se pudo analizar la carpeta'));
      return;
    }

    if (!preview.deleted_count) {
      const msg = preview.exceeded
        ? 'No hay archivos elegibles para eliminar.'
        : `La biblioteca (${preview.remaining_mb} MB) ya está dentro del límite.`;
      showToast(msg);
      return;
    }

    const confirmed = window.confirm(
      `Se eliminarán permanentemente ${preview.deleted_count} documentos HTML más antiguos (${preview.freed_mb} MB) para dejar la biblioteca en ${preview.remaining_mb} MB.\n\n¿Deseas continuar?`
    );
    if (!confirmed) return;

    const execRes = await fetch('/api/cleanup-library', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        dry_run: false,
        max_library_size_mb: Number.isFinite(maxVal) ? maxVal : currentConfig.max_library_size_mb,
        cleanup_margin_mb: Number.isFinite(marginVal) ? marginVal : currentConfig.cleanup_margin_mb
      })
    });
    const result = await execRes.json();
    if (execRes.ok) {
      showToast(`Limpieza completada: ${result.deleted_count} docs (${result.freed_mb} MB liberados)`);
      loadConfig();
    } else {
      showToast('Error ejecutando limpieza');
    }
  } catch (err) {
    console.error('Error ejecutando limpieza manual:', err);
    showToast('Error de comunicación al limpiar biblioteca');
  }
}

async function minimizeAppWindow() {
  try {
    await fetch('/api/minimize-window', { method: 'POST' });
  } catch (e) {
    console.warn('Aviso minimizando ventana vía API:', e);
  }
}

async function closeAppWindow() {
  try {
    await fetch('/api/close-window', { method: 'POST' });
  } catch (e) {
    console.warn('Aviso cerrando ventana vía API:', e);
  }
  try {
    window.close();
  } catch (e) {}
}

function togglePreferencesPopover(event) {
  if (event) event.stopPropagation();
  const pop = document.getElementById('preferencesPopover');
  const btn = document.getElementById('settingsBtn');
  if (!pop || !btn) return;
  const isOpen = pop.classList.toggle('open');
  btn.classList.toggle('active', isOpen);
  btn.setAttribute('aria-expanded', isOpen ? 'true' : 'false');
}

function closePreferencesPopover() {
  const pop = document.getElementById('preferencesPopover');
  const btn = document.getElementById('settingsBtn');
  if (!pop || !btn || !pop.classList.contains('open')) return;
  pop.classList.remove('open');
  btn.classList.remove('active');
  btn.setAttribute('aria-expanded', 'false');
}

function dismissResultCard() {
  const card = document.getElementById('resultCard');
  if (card) card.style.display = 'none';
}

async function browseFolder() {
  try {
    const res = await fetch('/api/browse-folder', { method: 'POST' });
    const data = await res.json();
    if (data.chosen_path) {
      currentConfig.root_dir = data.chosen_path;
      renderRootDir(data.chosen_path);
      showToast('Directorio raíz actualizado');
      loadConfig();
    }
  } catch (e) {
    console.error('Error seleccionando carpeta:', e);
  }
}

function openCurrentFolder() {
  fetch('/api/open-folder', { method: 'POST' });
}

function openLogs() {
  fetch('/api/open-logs', { method: 'POST' }).catch(() => {});
  showToast('Abriendo debug_log.txt...');
}

async function browseFile() {
  try {
    const res = await fetch('/api/browse-file', { method: 'POST' });
    const data = await res.json();
    if (data.file_path) {
      selectedFilePath = data.file_path;
      document.getElementById('selectedFileName').textContent = data.filename;
      document.getElementById('selectedFileBadge').style.display = 'flex';
      document.getElementById('dropzone').style.display = 'none';
      updateHeroButtons();
    }
  } catch (e) {
    console.error('Error seleccionando archivo:', e);
  }
}

function clearSelectedFile() {
  selectedFilePath = '';
  document.getElementById('selectedFileBadge').style.display = 'none';
  document.getElementById('dropzone').style.display = 'flex';
}

async function getClipboardText() {
  try {
    const res = await fetch('/api/clipboard');
    if (res.ok) {
      const data = await res.json();
      if (data && typeof data.text === 'string') {
        return data.text;
      }
    }
  } catch (err) {
    console.warn('Backend clipboard endpoint no disponible, recurriendo a Web API:', err);
  }

  if (navigator.clipboard && navigator.clipboard.readText) {
    return await navigator.clipboard.readText();
  }

  throw new Error('No se pudo acceder al portapapeles');
}

async function pasteClipboard() {
  try {
    const text = await getClipboardText();
    if (text && text.trim()) {
      const ta = document.getElementById('markdownInput');
      ta.value = text;
      updateCounters();
      showToast('Texto pegado del portapapeles');
    } else {
      showToast('El portapapeles está vacío o no contiene texto');
    }
  } catch (e) {
    showToast('Usa Ctrl + V para pegar');
  }
}

function clearTextarea() {
  document.getElementById('markdownInput').value = '';
  updateCounters();
}

function updateCounters() {
  const val = document.getElementById('markdownInput').value;
  const chars = val.length;
  const words = val.trim() ? val.trim().split(/\s+/).length : 0;
  document.getElementById('charCount').textContent = `${chars} caracteres · ${words} palabras`;
}

async function pasteAndConvert() {
  let text = '';
  try {
    text = await getClipboardText();
  } catch (err) {
    console.error('Error al leer portapapeles:', err);
    showToast('No se pudo leer el portapapeles. Usa Ctrl+V y presiona Convertir');
    return;
  }

  if (!text || !text.trim()) {
    showToast('El portapapeles está vacío o no contiene texto');
    return;
  }

  if (activeTab !== 'text') {
    switchTab('text');
  }

  const ta = document.getElementById('markdownInput');
  ta.value = text;
  updateCounters();

  showToast('Pegando del portapapeles y convirtiendo...');
  await performConversion();
}

async function performConversion() {
  const pasteBtn = document.getElementById('pasteAndConvertBtn');
  const convertBtn = document.getElementById('convertBtn');
  const customTitle = document.getElementById('customTitleInput').value.trim();

  const readCodeToggle = document.getElementById('readCodeAloudToggle');
  const tocLevelSelect = document.getElementById('tocMaxLevelSelect');
  const tocCollapsedToggle = document.getElementById('tocCollapsedToggle');
  const fontSizeSelect = document.getElementById('outputFontSizeSelect');
  const wideModeToggle = document.getElementById('wideModeToggle');
  const parsedTocLevel = tocLevelSelect ? parseInt(tocLevelSelect.value, 10) : NaN;
  let payload = {
    custom_title: customTitle,
    auto_open: document.getElementById('autoOpenToggle').checked,
    read_code_aloud: readCodeToggle ? readCodeToggle.checked : !!currentConfig.read_code_aloud,
    toc_max_level: Number.isFinite(parsedTocLevel) ? parsedTocLevel : (currentConfig.toc_max_level ?? 4),
    toc_collapsed: tocCollapsedToggle ? tocCollapsedToggle.checked : !!currentConfig.toc_collapsed,
    output_font_size: fontSizeSelect ? fontSizeSelect.value : (currentConfig.output_font_size || 'md'),
    wide_mode: wideModeToggle ? wideModeToggle.checked : !!currentConfig.wide_mode
  };

  if (activeTab === 'file') {
    if (!selectedFilePath) {
      showToast('Por favor selecciona un archivo .md');
      return;
    }
    payload.file_path = selectedFilePath;
  } else {
    const text = document.getElementById('markdownInput').value.trim();
    if (!text) {
      showToast('Por favor escribe o pega texto Markdown');
      return;
    }
    payload.text = text;
  }

  [pasteBtn, convertBtn].forEach(b => {
    if (b) {
      b.style.opacity = '0.6';
      b.style.pointerEvents = 'none';
    }
  });

  try {
    console.log('[App] Enviando Markdown al motor para conversión...');
    const res = await fetchWithRetry('/api/convert', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    }, 2, 350, 15000);

    const data = await res.json();
    if (data.success) {
      lastGeneratedResult = data;
      document.getElementById('resultDocTitle').textContent = data.title;
      document.getElementById('resultPath').textContent = data.file_path;
      document.getElementById('resultCard').style.display = 'flex';
      if (data.cleanup && data.cleanup.deleted_count > 0) {
        showToast(`¡HTML generado! Limpieza: -${data.cleanup.deleted_count} antiguos (${data.cleanup.freed_mb} MB liberados)`);
      } else {
        showToast('¡HTML generado exitosamente!');
      }
      const actionSelect = document.getElementById('onConvertActionSelect');
      const action = actionSelect
        ? actionSelect.value
        : (currentConfig.on_convert_action || (currentConfig.close_on_convert ? 'close' : 'none'));
      if (action === 'close') {
        setTimeout(closeAppWindow, 250);
      } else if (action === 'minimize') {
        setTimeout(minimizeAppWindow, 250);
      }
      loadConfig();
    } else {
      showToast('Error: ' + (data.error || 'No se pudo convertir'));
    }
  } catch (err) {
    console.error('Error al convertir:', err);
    if (err && err.name === 'AbortError') {
      showToast('Tiempo de espera agotado con el motor (Timeout). Revisa Logs');
    } else {
      showToast('Error de comunicación con el motor. Revisa Logs');
    }
  } finally {
    [pasteBtn, convertBtn].forEach(b => {
      if (b) {
        b.style.opacity = '1';
        b.style.pointerEvents = 'auto';
      }
    });
  }
}

function openGeneratedDoc() {
  if (lastGeneratedResult) {
    openUrl(lastGeneratedResult.file_url);
  }
}

function copyGeneratedLink() {
  if (lastGeneratedResult) {
    copyText(lastGeneratedResult.file_url, 'Enlace copiado al portapapeles');
  }
}

function openIndexInBrowser() {
  fetch('/api/open-index', { method: 'POST' });
}

function openUrl(url) {
  fetch('/api/open-file', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ url: url })
  });
}

function copyText(str, msg) {
  navigator.clipboard.writeText(str).then(() => {
    showToast(msg || 'Copiado al portapapeles');
  });
}

const dropzone = document.getElementById('dropzone');
if (dropzone) {
  ['dragenter', 'dragover'].forEach(name => {
    dropzone.addEventListener(name, (e) => {
      e.preventDefault();
      dropzone.classList.add('dragover');
    });
  });
  ['dragleave', 'drop'].forEach(name => {
    dropzone.addEventListener(name, (e) => {
      e.preventDefault();
      dropzone.classList.remove('dragover');
    });
  });
  dropzone.addEventListener('drop', (e) => {
    const files = e.dataTransfer.files;
    if (files.length > 0) {
      const file = files[0];
      const reader = new FileReader();
      reader.onload = (re) => {
        document.getElementById('markdownInput').value = re.target.result;
        switchTab('text');
        updateCounters();
        showToast(`Cargado contenido de ${file.name}`);
      };
      reader.readAsText(file, 'UTF-8');
    }
  });
}

// Window-level Drag & Drop support
window.addEventListener('dragover', (e) => {
  e.preventDefault();
});
window.addEventListener('drop', (e) => {
  e.preventDefault();
  const files = e.dataTransfer && e.dataTransfer.files;
  if (files && files.length > 0) {
    const file = files[0];
    const reader = new FileReader();
    reader.onload = (re) => {
      document.getElementById('markdownInput').value = re.target.result;
      switchTab('text');
      updateCounters();
      showToast(`Cargado contenido de ${file.name}`);
    };
    reader.readAsText(file, 'UTF-8');
  }
});

document.addEventListener('click', (e) => {
  const pop = document.getElementById('preferencesPopover');
  const btn = document.getElementById('settingsBtn');
  if (!pop || !pop.classList.contains('open')) return;
  if (!pop.contains(e.target) && (!btn || !btn.contains(e.target))) {
    closePreferencesPopover();
  }
});

document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') {
    closePreferencesPopover();
    return;
  }
  if ((e.ctrlKey || e.metaKey) && e.shiftKey && (e.key === 'V' || e.key === 'v')) {
    e.preventDefault();
    pasteAndConvert();
  } else if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
    e.preventDefault();
    performConversion();
  }
});

const HEARTBEAT_INTERVAL_MS = 3500;
const HEARTBEAT_RETRY_MS = 1500;
const HEARTBEAT_TIMEOUT_MS = 6000;
// Tiempo sin latidos exitosos antes de mostrar "Reconectando..." (tolera reposo, suspensión y throttling)
const RECONNECT_GRACE_MS = 20000;

let heartbeatWorker = null;
let heartbeatInFlight = false;
let heartbeatTimer = null;
let engineIsActive = true;
let lastHeartbeatOkAt = Date.now();

function updateEngineStatus(isActive) {
  const text = document.getElementById('engineStatus');
  const dot = document.querySelector('.status-dot');
  const capsule = document.querySelector('.status-capsule');
  if (isActive) {
    if (text) text.textContent = 'Motor Activo';
    if (capsule) {
      capsule.style.background = 'var(--success-surface)';
      capsule.style.color = 'var(--success)';
      capsule.style.borderColor = 'rgba(91, 168, 123, 0.22)';
    }
    if (dot) {
      dot.style.background = 'var(--success)';
      dot.style.boxShadow = 'none';
    }
  } else {
    if (text) text.textContent = 'Reconectando...';
    if (capsule) {
      capsule.style.background = 'var(--danger-surface)';
      capsule.style.color = 'var(--danger)';
      capsule.style.borderColor = 'rgba(201, 104, 104, 0.25)';
    }
    if (dot) {
      dot.style.background = 'var(--danger)';
      dot.style.boxShadow = 'none';
    }
  }
}

function markHeartbeat(ok) {
  if (ok) {
    lastHeartbeatOkAt = Date.now();
    if (!engineIsActive) {
      engineIsActive = true;
      updateEngineStatus(true);
      loadConfig();
    }
    return;
  }
  if (engineIsActive && Date.now() - lastHeartbeatOkAt > RECONNECT_GRACE_MS) {
    engineIsActive = false;
    updateEngineStatus(false);
  }
}

function scheduleNextHeartbeat(delayMs) {
  clearTimeout(heartbeatTimer);
  heartbeatTimer = setTimeout(sendHeartbeat, delayMs);
}

async function sendHeartbeat() {
  if (heartbeatInFlight) return;
  heartbeatInFlight = true;
  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), HEARTBEAT_TIMEOUT_MS);
  let ok = false;
  try {
    const res = await fetch('/api/heartbeat', {
      method: 'POST',
      cache: 'no-store',
      signal: controller.signal
    });
    ok = res.ok;
  } catch (err) {
    ok = false;
  } finally {
    clearTimeout(timeoutId);
    heartbeatInFlight = false;
  }
  markHeartbeat(ok);
  scheduleNextHeartbeat(ok ? HEARTBEAT_INTERVAL_MS : HEARTBEAT_RETRY_MS);
}

// Tras reposo, bloqueo de pantalla o suspensión el navegador congela/ralentiza los temporizadores:
// se concede un nuevo periodo de gracia y se verifica el motor de inmediato.
function wakeUpHeartbeat() {
  if (engineIsActive) {
    lastHeartbeatOkAt = Date.now();
  }
  sendHeartbeat();
}

try {
  // Las URLs relativas no se resuelven dentro de un Worker creado desde Blob: se usa el origen absoluto.
  const heartbeatUrl = `${location.origin}/api/heartbeat`;
  const workerCode = `
    const URL_HB = ${JSON.stringify(heartbeatUrl)};
    async function beat() {
      const controller = new AbortController();
      const t = setTimeout(() => controller.abort(), ${HEARTBEAT_TIMEOUT_MS});
      try {
        const res = await fetch(URL_HB, { method: 'POST', cache: 'no-store', signal: controller.signal });
        self.postMessage({ ok: res.ok });
      } catch (e) {
        self.postMessage({ ok: false });
      } finally {
        clearTimeout(t);
      }
    }
    setInterval(beat, ${HEARTBEAT_INTERVAL_MS});
  `;
  const blob = new Blob([workerCode], { type: 'application/javascript' });
  heartbeatWorker = new Worker(URL.createObjectURL(blob));
  heartbeatWorker.onmessage = (ev) => markHeartbeat(!!(ev.data && ev.data.ok));
} catch (e) {
  console.warn('Web Worker no disponible, operando en hilo principal:', e);
}

sendHeartbeat();

window.addEventListener('focus', () => {
  wakeUpHeartbeat();
  loadConfig();
});
window.addEventListener('online', wakeUpHeartbeat);
window.addEventListener('pageshow', () => {
  shutdownNotified = false;
  wakeUpHeartbeat();
});
document.addEventListener('resume', wakeUpHeartbeat);
document.addEventListener('visibilitychange', () => {
  if (document.visibilityState === 'visible') {
    wakeUpHeartbeat();
    loadConfig();
  }
});

function notifyShutdown() {
  if (shutdownNotified) return;
  shutdownNotified = true;
  try {
    const payload = JSON.stringify({ reason: 'window_unload' });
    if (navigator.sendBeacon) {
      navigator.sendBeacon('/api/shutdown', payload);
    } else {
      fetch('/api/shutdown', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: payload,
        keepalive: true
      }).catch(() => {});
    }
  } catch (e) {}
}
window.addEventListener('pagehide', (e) => {
  // Congelación/bfcache (persisted) no es un cierre real de la ventana
  if (e && e.persisted) return;
  notifyShutdown();
});
window.addEventListener('beforeunload', notifyShutdown);

loadConfig();
updateCounters();
