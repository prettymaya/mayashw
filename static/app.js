const state = {
  catalog: { sources: [], items: [] },
  selectedId: "",
  done: JSON.parse(localStorage.getItem("sourceTranscripts.done") || "{}"),
  theme: localStorage.getItem("sourceTranscripts.theme") || "light",
};

const els = {
  sourceFilter: document.getElementById("sourceFilter"),
  categoryFilter: document.getElementById("categoryFilter"),
  statusFilter: document.getElementById("statusFilter"),
  searchInput: document.getElementById("searchInput"),
  clearSearch: document.getElementById("clearSearch"),
  stats: document.getElementById("stats"),
  historyDateFilter: document.getElementById("historyDateFilter"),
  historyList: document.getElementById("historyList"),
  resultCount: document.getElementById("resultCount"),
  lessonList: document.getElementById("lessonList"),
  detail: document.getElementById("detail"),
  themeToggle: document.getElementById("themeToggle"),
};

async function loadCatalog() {
  const response = await fetch("data/catalog.json", { cache: "no-store" });
  if (!response.ok) throw new Error("data/catalog.json bulunamadı. Önce importer çalıştır.");
  state.catalog = await response.json();
  setupFilters();
  applyTheme();
  render();
}

function setupFilters() {
  els.sourceFilter.innerHTML = [
    `<option value="all">Tüm kaynaklar</option>`,
    ...state.catalog.sources.map((source) => (
      `<option value="${source.key}">${escapeHtml(source.name)} (${source.count})</option>`
    )),
  ].join("");
  syncCategoryFilter();
  els.sourceFilter.addEventListener("input", () => {
    syncCategoryFilter();
    render();
  });
  for (const el of [els.categoryFilter, els.statusFilter, els.searchInput]) {
    el.addEventListener("input", render);
  }
  els.historyDateFilter.addEventListener("input", render);
  els.clearSearch.addEventListener("click", () => {
    els.searchInput.value = "";
    render();
    els.searchInput.focus();
  });
  els.themeToggle.addEventListener("click", () => {
    state.theme = state.theme === "dark" ? "light" : "dark";
    localStorage.setItem("sourceTranscripts.theme", state.theme);
    applyTheme();
  });
}

function syncCategoryFilter() {
  const source = els.sourceFilter.value;
  const categories = new Map();
  for (const item of state.catalog.items) {
    if (source !== "all" && item.source_key !== source) continue;
    const key = item.category_key || item.source_key;
    const name = item.category_name || item.source_name;
    categories.set(key, { key, name, count: (categories.get(key)?.count || 0) + 1 });
  }
  const previous = els.categoryFilter.value;
  const rows = [...categories.values()].sort((a, b) => a.name.localeCompare(b.name));
  els.categoryFilter.innerHTML = [
    `<option value="all">Tüm kategoriler</option>`,
    ...rows.map((category) => (
      `<option value="${category.key}">${escapeHtml(category.name)} (${category.count})</option>`
    )),
  ].join("");
  if ([...els.categoryFilter.options].some((option) => option.value === previous)) {
    els.categoryFilter.value = previous;
  }
}

function applyTheme() {
  document.documentElement.dataset.theme = state.theme;
  els.themeToggle.textContent = state.theme === "dark" ? "Light" : "Dark";
}

function filteredItems() {
  const source = els.sourceFilter.value;
  const category = els.categoryFilter.value;
  const status = els.statusFilter.value;
  const terms = els.searchInput.value
    .trim()
    .split(/\s+/)
    .map(normalizeSearchText)
    .filter(Boolean);
  return state.catalog.items.filter((item) => {
    if (source !== "all" && item.source_key !== source) return false;
    if (category !== "all" && (item.category_key || item.source_key) !== category) return false;
    const isDone = Boolean(state.done[item.id]);
    if (status === "done" && !isDone) return false;
    if (status === "todo" && isDone) return false;
    if (!terms.length) return true;
    const haystack = normalizeSearchText([item.title, item.source_name, item.category_name, item.url].join(" "));
    return terms.every((term) => haystack.includes(term));
  });
}

function normalizeSearchText(value) {
  return String(value || "")
    .toLowerCase()
    .replaceAll("https://www.", "")
    .replaceAll("http://www.", "")
    .replaceAll("https://", "")
    .replaceAll("http://", "")
    .replaceAll("www.", "");
}

function render() {
  const items = filteredItems();
  renderStats(items);
  renderHistory();
  renderList(items);
  const selected = items.find((item) => item.id === state.selectedId) || items[0];
  if (selected) {
    state.selectedId = selected.id;
    renderDetail(selected);
  } else {
    els.detail.innerHTML = `<div class="empty">Filtreye uyan ders yok.</div>`;
  }
}

function renderStats(items) {
  const total = state.catalog.items.length;
  const doneCount = state.catalog.items.filter((item) => state.done[item.id]).length;
  const today = localDateKey();
  const todayCount = Object.values(state.done).filter((entry) => entry?.date === today).length;
  els.stats.innerHTML = [
    stat("Toplam", total),
    stat("Filtre", items.length),
    stat("Biten", doneCount),
    stat("Bugün", todayCount),
  ].join("");
}

function stat(label, value) {
  return `<div><strong>${value}</strong><span>${label}</span></div>`;
}

function renderHistory() {
  const rows = doneRows();
  const dates = [...new Set(rows.map((row) => row.date))].sort((a, b) => b.localeCompare(a));
  const previous = els.historyDateFilter.value || "all";
  els.historyDateFilter.innerHTML = [
    `<option value="all">Tüm günler (${rows.length})</option>`,
    ...dates.map((date) => {
      const count = rows.filter((row) => row.date === date).length;
      return `<option value="${date}">${escapeHtml(formatDate(date))} (${count})</option>`;
    }),
  ].join("");
  els.historyDateFilter.value = [...els.historyDateFilter.options].some((option) => option.value === previous)
    ? previous
    : "all";

  const selectedDate = els.historyDateFilter.value;
  const visibleRows = rows.filter((row) => selectedDate === "all" || row.date === selectedDate);
  if (!visibleRows.length) {
    els.historyList.innerHTML = `<div class="historyEmpty">Henüz shadowing kaydı yok.</div>`;
    return;
  }

  const grouped = groupByDate(visibleRows);
  els.historyList.innerHTML = Object.entries(grouped).map(([date, dateRows]) => `
    <section class="historyDay">
      <div class="historyDate">
        <strong>${escapeHtml(formatDate(date))}</strong>
        <span>${dateRows.length} ders</span>
      </div>
      <div class="historyItems">
        ${dateRows.map((row) => `
          <button class="historyItem" type="button" data-id="${row.item.id}">
            <strong>${escapeHtml(row.item.title)}</strong>
            <span>${escapeHtml(row.item.source_name)} · ${escapeHtml(row.item.category_name || row.item.source_name)}</span>
          </button>
        `).join("")}
      </div>
    </section>
  `).join("");
  els.historyList.querySelectorAll("[data-id]").forEach((button) => {
    button.addEventListener("click", () => {
      state.selectedId = button.dataset.id;
      const item = state.catalog.items.find((entry) => entry.id === state.selectedId);
      if (item) renderDetail(item);
      window.scrollTo({ top: 0, behavior: "smooth" });
    });
  });
}

function doneRows() {
  return Object.entries(state.done)
    .map(([id, entry]) => {
      const item = state.catalog.items.find((catalogItem) => catalogItem.id === id);
      if (!item || !entry?.date) return null;
      return {
        item,
        date: entry.date,
        at: entry.at || `${entry.date}T00:00:00`,
      };
    })
    .filter(Boolean)
    .sort((a, b) => b.at.localeCompare(a.at));
}

function groupByDate(rows) {
  return rows.reduce((groups, row) => {
    groups[row.date] ||= [];
    groups[row.date].push(row);
    return groups;
  }, {});
}

function formatDate(dateKey) {
  const [year, month, day] = String(dateKey).split("-").map(Number);
  if (!year || !month || !day) return dateKey;
  return new Date(year, month - 1, day).toLocaleDateString("tr-TR", {
    day: "2-digit",
    month: "long",
    year: "numeric",
    weekday: "short",
  });
}

function localDateKey(date = new Date()) {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function renderList(items) {
  els.resultCount.textContent = `${items.length} ders`;
  els.lessonList.innerHTML = items.map((item) => {
    const active = item.id === state.selectedId ? " active" : "";
    const done = state.done[item.id] ? " done" : "";
    return `
      <button class="lesson${active}${done}" type="button" data-id="${item.id}">
        <strong>${escapeHtml(item.title)}</strong>
        <span>${escapeHtml(item.source_name)} · ${escapeHtml(item.category_name || item.source_name)}</span>
      </button>
    `;
  }).join("");
  els.lessonList.querySelectorAll("[data-id]").forEach((button) => {
    button.addEventListener("click", () => {
      state.selectedId = button.dataset.id;
      const item = state.catalog.items.find((entry) => entry.id === state.selectedId);
      if (item) renderDetail(item);
      renderList(filteredItems());
      window.scrollTo({ top: 0, behavior: "smooth" });
    });
  });
}

function renderDetail(item) {
  const isDone = Boolean(state.done[item.id]);
  els.detail.innerHTML = `
    <div class="detailHead">
      <div>
        <p>${escapeHtml(item.source_name)}</p>
        <p>${escapeHtml(item.category_name || item.source_name)}</p>
        <h2>${escapeHtml(item.title)}</h2>
        <a class="sourceButton" href="${item.url}" target="_blank" rel="noreferrer">Kaynakta aç</a>
      </div>
      <div class="actions">
        <button id="toggleDone" type="button">${isDone ? "Yapılmadı yap" : "Shadowing yaptım"}</button>
      </div>
    </div>
    <div class="empty">Kaynak sayfada video/ses ve varsa transcript bulunur.</div>
  `;
  document.getElementById("toggleDone").addEventListener("click", () => toggleDone(item.id));
}

function toggleDone(id) {
  if (state.done[id]) {
    delete state.done[id];
  } else {
    state.done[id] = { date: localDateKey(), at: new Date().toISOString() };
  }
  localStorage.setItem("sourceTranscripts.done", JSON.stringify(state.done));
  render();
}

function escapeHtml(value) {
  return String(value || "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

loadCatalog().catch((error) => {
  els.detail.innerHTML = `<div class="empty">${escapeHtml(error.message)}</div>`;
});
