(() => {
  const sidebar = document.getElementById('history-sidebar');
  const listEl = document.getElementById('history-list');
  const loadingEl = document.getElementById('history-loading');
  const emptyEl = document.getElementById('history-empty');
  const errorEl = document.getElementById('history-error');
  const scrollEl = document.getElementById('history-scroll');

  const menuEl = document.getElementById('context-menu');

  if (!sidebar || !listEl || !loadingEl || !emptyEl || !errorEl || !scrollEl || !menuEl) return;

  /** @type {{ pinned: any[], folders: any[], ungrouped: any[] } | null} */
  let latest = null;

  function show(el) { el.classList.remove('hidden'); }
  function hide(el) { el.classList.add('hidden'); }

  function clampToViewport(x, y, w, h) {
    const pad = 8;
    const maxX = window.innerWidth - w - pad;
    const maxY = window.innerHeight - h - pad;
    return {
      x: Math.max(pad, Math.min(x, maxX)),
      y: Math.max(pad, Math.min(y, maxY)),
    };
  }

  function closeMenu() {
    menuEl.innerHTML = '';
    menuEl.setAttribute('aria-hidden', 'true');
    hide(menuEl);
  }

  function openMenuAt(x, y, items) {
    menuEl.innerHTML = '';
    for (const it of items) {
      if (it.type === 'sep') {
        const sep = document.createElement('div');
        sep.className = 'context-menu__sep';
        menuEl.appendChild(sep);
        continue;
      }
      const btn = document.createElement('div');
      btn.className = 'context-menu__item' + (it.danger ? ' context-menu__item--danger' : '');
      btn.setAttribute('role', 'menuitem');
      btn.tabIndex = 0;
      btn.textContent = it.label;
      btn.addEventListener('click', async (e) => {
        e.stopPropagation();
        closeMenu();
        await it.onClick();
      });
      btn.addEventListener('keydown', async (e) => {
        if (e.key === 'Enter') {
          e.preventDefault();
          closeMenu();
          await it.onClick();
        }
      });
      menuEl.appendChild(btn);
    }

    show(menuEl);
    menuEl.setAttribute('aria-hidden', 'false');
    menuEl.style.left = '0px';
    menuEl.style.top = '0px';
    const rect = menuEl.getBoundingClientRect();
    const pos = clampToViewport(x, y, rect.width, rect.height);
    menuEl.style.left = pos.x + 'px';
    menuEl.style.top = pos.y + 'px';
  }

  function apiFetch(path, options) {
    return fetch(path, {
      ...options,
      headers: {
        'Content-Type': 'application/json',
        ...(options && options.headers ? options.headers : {}),
      },
    });
  }

  async function loadHistory() {
    hide(errorEl);
    hide(emptyEl);
    hide(listEl);
    show(loadingEl);
    latest = null;
    try {
      const res = await fetch('/api/history');
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || `HTTP ${res.status}`);
      }
      latest = await res.json();
      renderHistory(latest);
    } catch (e) {
      errorEl.textContent = e && e.message ? e.message : '加载失败';
      show(errorEl);
    } finally {
      hide(loadingEl);
    }
  }

  function iconForType(t) {
    if (t === 'single') return '📄';
    if (t === 'compare') return '🆚';
    if (t === 'search') return '🔎';
    return '📌';
  }

  function buildNavUrl(item) {
    const qp = item.query_params || {};
    if (item.query_type === 'single') {
      return '/report?history_id=' + encodeURIComponent(String(item.id));
    }
    if (item.query_type === 'compare') {
      const ids = Array.isArray(qp.game_ids) ? qp.game_ids : [];
      return '/compare?game_ids=' + encodeURIComponent(ids.join(','));
    }
    if (item.query_type === 'search') {
      const query = qp.query || '';
      const topN = qp.top_n != null ? String(qp.top_n) : '5';
      return '/compare?search=' + encodeURIComponent(query) + '&top_n=' + encodeURIComponent(topN);
    }
    return '/';
  }

  function makeHistoryItemEl(item) {
    const el = document.createElement('div');
    el.className = 'history-item';
    el.dataset.kind = 'history';
    el.dataset.historyId = String(item.id);
    el.innerHTML = `
      <span class="text-sm">${iconForType(item.query_type)}</span>
      <span class="history-item__name text-sm text-gray-800">${escapeHtml(item.name || '')}</span>
      ${item.pinned ? '<span class="text-xs text-amber-500">📌</span>' : ''}
    `;
    el.addEventListener('click', () => {
      const url = buildNavUrl(item);
      window.location.href = url;
    });
    el.addEventListener('contextmenu', (e) => {
      e.preventDefault();
      e.stopPropagation();
      openHistoryMenu(e.clientX, e.clientY, item);
    });
    return el;
  }

  function makeFolderEl(folder) {
    const wrap = document.createElement('div');
    wrap.className = 'history-folder';
    wrap.dataset.kind = 'folder';
    wrap.dataset.folderId = String(folder.id);

    const header = document.createElement('div');
    header.className = 'history-folder__header';
    header.innerHTML = `
      <div class="flex items-center gap-2 min-w-0">
        <span class="text-sm">📁</span>
        <span class="text-sm text-gray-800 truncate">${escapeHtml(folder.name || '')}</span>
        ${folder.pinned ? '<span class="text-xs text-amber-500">📌</span>' : ''}
      </div>
      <span class="text-xs text-gray-400">${Array.isArray(folder.items) ? folder.items.length : 0}</span>
    `;
    header.addEventListener('click', () => {
      items.classList.toggle('hidden');
    });
    header.addEventListener('contextmenu', (e) => {
      e.preventDefault();
      e.stopPropagation();
      openFolderMenu(e.clientX, e.clientY, folder);
    });

    const items = document.createElement('div');
    items.className = 'history-folder__items';
    const arr = Array.isArray(folder.items) ? folder.items : [];
    for (const it of arr) items.appendChild(makeHistoryItemEl(it));

    wrap.appendChild(header);
    wrap.appendChild(items);
    return wrap;
  }

  function renderHistory(data) {
    listEl.innerHTML = '';

    const pinned = Array.isArray(data.pinned) ? data.pinned : [];
    const folders = Array.isArray(data.folders) ? data.folders : [];
    const ungrouped = Array.isArray(data.ungrouped) ? data.ungrouped : [];

    const total = pinned.length + ungrouped.length + folders.reduce((n, f) => n + (Array.isArray(f.items) ? f.items.length : 0), 0);
    if (total === 0) {
      show(emptyEl);
      return;
    }

    if (pinned.length) {
      listEl.appendChild(sectionTitle('📌 置顶'));
      for (const it of pinned) listEl.appendChild(makeHistoryItemEl(it));
    }

    if (folders.length) {
      listEl.appendChild(sectionTitle('📁 文件夹'));
      for (const f of folders) listEl.appendChild(makeFolderEl(f));
    }

    if (ungrouped.length) {
      listEl.appendChild(sectionTitle('🗂 未分组'));
      for (const it of ungrouped) listEl.appendChild(makeHistoryItemEl(it));
    }

    show(listEl);
  }

  function sectionTitle(text) {
    const el = document.createElement('div');
    el.className = 'text-xs font-semibold text-gray-500 px-1';
    el.textContent = text;
    return el;
  }

  function escapeHtml(s) {
    return String(s)
      .replaceAll('&', '&amp;')
      .replaceAll('<', '&lt;')
      .replaceAll('>', '&gt;')
      .replaceAll('"', '&quot;')
      .replaceAll("'", '&#039;');
  }

  async function renameHistory(item) {
    const next = window.prompt('重命名', item.name || '');
    if (!next) return;
    const res = await apiFetch(`/api/history/${item.id}`, {
      method: 'PATCH',
      body: JSON.stringify({ name: next }),
    });
    if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || `HTTP ${res.status}`);
    await loadHistory();
  }

  async function deleteHistory(item) {
    const ok = window.confirm(`确认删除「${item.name || ''}」？`);
    if (!ok) return;
    const res = await apiFetch(`/api/history/${item.id}`, { method: 'DELETE' });
    if (!res.ok && res.status !== 204) {
      throw new Error((await res.json().catch(() => ({}))).detail || `HTTP ${res.status}`);
    }
    await loadHistory();
  }

  async function togglePinHistory(item) {
    const res = await apiFetch(`/api/history/${item.id}`, {
      method: 'PATCH',
      body: JSON.stringify({ pinned: !item.pinned }),
    });
    if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || `HTTP ${res.status}`);
    await loadHistory();
  }

  async function moveHistoryToFolder(item, folderId) {
    const res = await apiFetch(`/api/history/${item.id}`, {
      method: 'PATCH',
      body: JSON.stringify({ folder_id: folderId }),
    });
    if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || `HTTP ${res.status}`);
    await loadHistory();
  }

  async function createFolderFlow(defaultName) {
    const name = window.prompt('新建文件夹', defaultName || '未命名文件夹');
    if (!name) return null;
    const res = await apiFetch('/api/folders', {
      method: 'POST',
      body: JSON.stringify({ name }),
    });
    if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || `HTTP ${res.status}`);
    const created = await res.json();
    await loadHistory();
    return created;
  }

  async function renameFolder(folder) {
    const next = window.prompt('重命名文件夹', folder.name || '');
    if (!next) return;
    const res = await apiFetch(`/api/folders/${folder.id}`, {
      method: 'PATCH',
      body: JSON.stringify({ name: next }),
    });
    if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || `HTTP ${res.status}`);
    await loadHistory();
  }

  async function deleteFolder(folder) {
    const ok = window.confirm(`确认删除文件夹「${folder.name || ''}」？文件夹内历史将移至未分组。`);
    if (!ok) return;
    const res = await apiFetch(`/api/folders/${folder.id}`, { method: 'DELETE' });
    if (!res.ok && res.status !== 204) {
      throw new Error((await res.json().catch(() => ({}))).detail || `HTTP ${res.status}`);
    }
    await loadHistory();
  }

  async function togglePinFolder(folder) {
    const res = await apiFetch(`/api/folders/${folder.id}`, {
      method: 'PATCH',
      body: JSON.stringify({ pinned: !folder.pinned }),
    });
    if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || `HTTP ${res.status}`);
    await loadHistory();
  }

  function openHistoryMenu(x, y, item) {
    const folders = latest && Array.isArray(latest.folders) ? latest.folders : [];
    const moveItems = [
      { label: '移到：未分组', onClick: () => moveHistoryToFolder(item, null) },
      ...folders.map(f => ({
        label: `移到：${f.name || '文件夹'}`,
        onClick: () => moveHistoryToFolder(item, f.id),
      })),
      { type: 'sep' },
      { label: '新建文件夹并移动…', onClick: async () => {
        const created = await createFolderFlow('');
        if (created && created.id) await moveHistoryToFolder(item, created.id);
      }},
    ];

    openMenuAt(x, y, [
      { label: '重命名…', onClick: () => renameHistory(item) },
      { label: item.pinned ? '取消置顶' : '置顶', onClick: () => togglePinHistory(item) },
      { type: 'sep' },
      ...moveItems,
      { type: 'sep' },
      { label: '删除', danger: true, onClick: () => deleteHistory(item) },
    ]);
  }

  function openFolderMenu(x, y, folder) {
    openMenuAt(x, y, [
      { label: '重命名…', onClick: () => renameFolder(folder) },
      { label: folder.pinned ? '取消置顶' : '置顶', onClick: () => togglePinFolder(folder) },
      { type: 'sep' },
      { label: '新建文件夹…', onClick: () => createFolderFlow('') },
      { type: 'sep' },
      { label: '删除文件夹', danger: true, onClick: () => deleteFolder(folder) },
    ]);
  }

  // 关闭菜单的全局交互
  window.addEventListener('click', closeMenu);
  window.addEventListener('blur', closeMenu);
  window.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') closeMenu();
  });
  scrollEl.addEventListener('scroll', closeMenu, { passive: true });

  // 侧边栏空白右键：快速新建文件夹
  sidebar.addEventListener('contextmenu', (e) => {
    const target = e.target;
    const hit = target && target.closest ? target.closest('[data-kind="history"],[data-kind="folder"]') : null;
    if (hit) return;
    e.preventDefault();
    e.stopPropagation();
    openMenuAt(e.clientX, e.clientY, [
      { label: '新建文件夹…', onClick: () => createFolderFlow('') },
      { label: '刷新', onClick: () => loadHistory() },
    ]);
  });

  loadHistory();
})();

