(() => {
  "use strict";

  const DATA_URL = "./data/pets.json";
  const PAGE_SIZE = 48;

  // Sprite-atlas frame layout used only to crop/animate the first (idle) row.
  const FRAME_LAYOUT = {
    petscodex: { cols: 8, rows: 9 },
    petdex: { cols: 6, rows: 1 },
    "codexpets-org": { cols: 8, rows: 9 },
    "codex-pets-net": { cols: 1, rows: 1 },
  };
  const FALLBACK_SHEET_LAYOUT = { cols: 8, rows: 9 };
  const SOURCE_FALLBACK_NAMES = {
    petscodex: "Pets Codex",
    "codex-pets-net": "Codex Pets",
    "codexpets-org": "Codex Pets Gallery",
    petdex: "Petdex",
  };
  const SOURCE_SHORT_NAMES = {
    petscodex: "PetsCodex",
    "codex-pets-net": "CodexPets",
    "codexpets-org": "Codexpets",
    petdex: "Petdex",
  };
  const DROPDOWN_GROUP_LIMIT = 120;

  const state = {
    data: null,
    pets: [],
    filtered: [],
    rendered: 0,
    query: "",
    source: "all",
    category: "all",
    sourceNames: {},
    byKey: new Map(),
    categoryCounts: new Map(),
    categoryGroups: new Map(),
    searchTimer: 0,
    toastTimer: 0,
    lastFocus: null,
  };

  const els = {};
  const $ = (id) => document.getElementById(id);

  document.addEventListener("DOMContentLoaded", init);

  async function init() {
    [
      "search",
      "clearSearch",
      "categorySelect",
      "sourceTabs",
      "resetFilters",
      "activeRow",
      "resultsInfo",
      "grid",
      "emptyState",
      "emptyReset",
      "loadMore",
      "endNote",
      "endCount",
      "sentinel",
      "stats",
      "footerMeta",
      "modal",
      "modalThumb",
      "modalTitle",
      "modalSource",
      "modalCats",
      "modalUrl",
      "modalSprite",
      "modalOpen",
      "modalSpriteLink",
      "toast",
    ].forEach((id) => {
      els[id] = $(id);
    });

    bindEvents();
    await loadData();
  }

  async function loadData() {
    els.resultsInfo.textContent = "正在加载宠物数据…";
    try {
      const response = await fetch(DATA_URL, { cache: "no-cache" });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const data = await response.json();
      state.data = data;
      state.pets = Array.isArray(data.pets) ? data.pets : [];
      for (const source of data.sources || []) {
        state.sourceNames[source.id] = source.name;
      }
      for (const pet of state.pets) {
        state.byKey.set(cardKey(pet), pet);
        for (const cat of pet.categories || []) {
          state.categoryCounts.set(cat, (state.categoryCounts.get(cat) || 0) + 1);
        }
      }
      buildStats();
      buildTabs();
      buildCategorySelect();
      restoreFromUrl();
      applyFilters();
    } catch (error) {
      console.error(error);
      els.resultsInfo.textContent = "宠物数据加载失败";
      els.emptyState.hidden = false;
      els.emptyState.querySelector("h2").textContent = "无法加载宠物数据";
      els.emptyState.querySelector("p").textContent =
        "请通过 HTTP 服务访问 docs 目录（例如：python -m http.server 8000 -d docs）。";
      els.emptyReset.hidden = true;
    }
  }

  function sourceName(id) {
    return state.sourceNames[id] || SOURCE_FALLBACK_NAMES[id] || id;
  }

  function sourceShortName(id) {
    return SOURCE_SHORT_NAMES[id] || sourceName(id);
  }

  function cardKey(pet) {
    return `${pet.source}|${pet.url}`;
  }

  // ------------------------------------------------------------- stats
  function buildStats() {
    const data = state.data;
    const sources = data.sources || [];
    const okSources = sources.filter((s) => s.count > 0);
    const frag = document.createDocumentFragment();

    frag.appendChild(
      statNode(`共 <strong>${state.pets.length.toLocaleString()}</strong> 只宠物`, true)
    );
    frag.appendChild(
      statNode(`来源 <strong>${okSources.length}</strong> 个`, true)
    );
    if (data.generatedAt) {
      const date = new Date(data.generatedAt);
      const label = Number.isNaN(date.getTime())
        ? data.generatedAt
        : date.toISOString().slice(0, 10);
      frag.appendChild(statNode(`更新于 <strong>${escapeHtml(label)}</strong>`, true));
    }
    for (const source of sources) {
      if (source.count > 0) continue;
      const reason =
        source.status === "unreachable"
          ? "站点不可达"
          : source.status === "empty"
            ? "未找到宠物"
            : "抓取失败";
      const node = statNode(
        `⚠ ${escapeHtml(source.id)} 未抓取到数据（${reason}）`,
        true
      );
      node.classList.add("warn");
      node.title = source.error || source.status || "";
      frag.appendChild(node);
    }
    els.stats.replaceChildren(frag);

    const footerParts = sources.map((s) => {
      const name = escapeHtml(s.name);
      const count =
        s.count > 0
          ? `（${s.count}）`
          : s.status === "empty"
            ? "（暂无数据）"
            : "（抓取失败）";
      if (s.home) {
        return `<a href="${escapeHtml(s.home)}" target="_blank" rel="noopener noreferrer">${name}</a>${count}`;
      }
      return `${name}${count}`;
    });
    els.footerMeta.innerHTML =
      `数据汇总自：${footerParts.join(" · ")}。仅收录名称、精灵图地址、页面地址与分类。`;
  }

  function statNode(html, allowHtml) {
    const span = document.createElement("span");
    span.className = "stat";
    if (allowHtml) span.innerHTML = html;
    else span.textContent = html;
    return span;
  }

  // -------------------------------------------------------------- tabs
  function buildTabs() {
    const frag = document.createDocumentFragment();

    const addTab = (id, label, count, disabled) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "tab";
      btn.dataset.source = id;
      btn.setAttribute("role", "tab");
      btn.setAttribute("aria-selected", String(state.source === id));
      if (state.source === id) btn.classList.add("active");
      if (disabled) {
        btn.disabled = true;
        btn.title = "抓取时该站点不可达";
      }
      const dot = document.createElement("span");
      dot.className = "dot";
      const text = document.createElement("span");
      text.textContent = label;
      const badge = document.createElement("span");
      badge.className = "count";
      badge.textContent = count.toLocaleString();
      btn.append(dot, text, badge);
      frag.appendChild(btn);
    };

    addTab("all", "全部来源", state.pets.length, false);
    for (const source of state.data.sources || []) {
      if (source.count > 0) {
        addTab(source.id, source.name, source.count, false);
      }
    }
    els.sourceTabs.replaceChildren(frag);
    updateTabState();
  }

  function updateTabState() {
    els.sourceTabs.querySelectorAll(".tab").forEach((tab) => {
      const active = tab.dataset.source === state.source;
      tab.classList.toggle("active", active);
      tab.setAttribute("aria-selected", String(active));
    });
  }

  // ---------------------------------------------------------- categories
  function splitCategory(cat) {
    const index = cat.indexOf(": ");
    if (index < 0) return { group: "其他", value: cat };
    return { group: cat.slice(0, index), value: cat.slice(index + 2) };
  }

  // Chips only show the leaf name: "Category: Anime / Pokemon" -> "Pokemon",
  // "Kind: character" -> "character". The full category stays in data-category/title.
  function categoryLabel(cat) {
    const { value } = splitCategory(cat);
    const slash = value.lastIndexOf("/");
    const leaf = (slash >= 0 ? value.slice(slash + 1) : value).trim();
    return leaf || value;
  }

  function buildCategorySelect() {
    const groups = new Map();
    for (const [cat, count] of state.categoryCounts) {
      const { group, value } = splitCategory(cat);
      if (!groups.has(group)) groups.set(group, []);
      groups.get(group).push({ cat, value, count });
    }
    state.categoryGroups = groups;

    const select = els.categorySelect;
    select.innerHTML = "";
    const allOption = document.createElement("option");
    allOption.value = "all";
    allOption.textContent = "全部分类";
    select.appendChild(allOption);

    const groupNames = [...groups.keys()].sort((a, b) => {
      const order = { Category: 0, Kind: 1, Vibe: 2, Tag: 3 };
      const oa = order[a] ?? 9;
      const ob = order[b] ?? 9;
      return oa - ob || a.localeCompare(b);
    });

    for (const group of groupNames) {
      const items = groups.get(group) || [];
      if (group === "Tag" && items.length > DROPDOWN_GROUP_LIMIT) continue;
      const optgroup = document.createElement("optgroup");
      optgroup.label = group;
      items.sort((a, b) => b.count - a.count || a.value.localeCompare(b.value));
      for (const item of items) {
        const option = document.createElement("option");
        option.value = item.cat;
        option.textContent = `${item.value} (${item.count})`;
        optgroup.appendChild(option);
      }
      select.appendChild(optgroup);
    }
    select.value = state.category;
  }

  function ensureCategoryOption(cat) {
    if (cat === "all") return;
    const select = els.categorySelect;
    if ([...select.options].some((o) => o.value === cat)) return;
    const { group, value } = splitCategory(cat);
    let optgroup = [...select.querySelectorAll("optgroup")].find(
      (g) => g.label === group
    );
    if (!optgroup) {
      optgroup = document.createElement("optgroup");
      optgroup.label = group;
      select.appendChild(optgroup);
    }
    const option = document.createElement("option");
    const count = state.categoryCounts.get(cat) || 0;
    option.value = cat;
    option.textContent = `${value} (${count})`;
    optgroup.appendChild(option);
  }

  // --------------------------------------------------------------- URL
  function restoreFromUrl() {
    const params = new URLSearchParams(location.search);
    const q = params.get("q") || "";
    const source = params.get("source") || "all";
    const cat = params.get("cat") || "all";

    state.query = q;
    els.search.value = q;
    els.clearSearch.hidden = !q;

    if (
      source === "all" ||
      (state.data.sources || []).some((s) => s.id === source && s.count > 0)
    ) {
      state.source = source;
    }
    if (cat !== "all" && state.categoryCounts.has(cat)) {
      state.category = cat;
      ensureCategoryOption(cat);
      els.categorySelect.value = cat;
    }
    updateTabState();
  }

  function syncUrl() {
    const params = new URLSearchParams();
    if (state.query.trim()) params.set("q", state.query.trim());
    if (state.source !== "all") params.set("source", state.source);
    if (state.category !== "all") params.set("cat", state.category);
    const qs = params.toString();
    const next = `${location.pathname}${qs ? `?${qs}` : ""}${location.hash}`;
    history.replaceState(null, "", next);
  }

  // ----------------------------------------------------------- filtering
  function computeFiltered() {
    const terms = state.query.trim().toLowerCase().split(/\s+/).filter(Boolean);
    const exactQuery = state.query.trim().toLowerCase();
    const source = state.source;
    const category = state.category;
    const rows = [];

    for (const pet of state.pets) {
      if (source !== "all" && pet.source !== source) continue;
      const cats = pet.categories || [];
      if (category !== "all" && !cats.includes(category)) continue;

      let score = 0;
      if (terms.length) {
        const name = String(pet.name || "").toLowerCase();
        const haystack = `${name} ${pet.url || ""} ${pet.source || ""} ${cats.join(" ")} ${pet.sprite || ""}`.toLowerCase();
        let matched = true;
        for (const term of terms) {
          if (!haystack.includes(term)) {
            matched = false;
            break;
          }
        }
        if (!matched) continue;
        if (name === exactQuery) score = 100;
        else if (name.startsWith(terms[0])) score = 30;
        else if (name.includes(terms[0])) score = 12;
      }
      rows.push({ pet, score });
    }

    if (terms.length) rows.sort((a, b) => b.score - a.score);
    state.filtered = rows.map((row) => row.pet);
  }

  function applyFilters() {
    computeFiltered();
    state.rendered = 0;
    els.grid.replaceChildren();
    renderActiveRow();
    syncUrl();
    renderNextPage();
  }

  function resetFilters() {
    state.query = "";
    state.source = "all";
    state.category = "all";
    els.search.value = "";
    els.clearSearch.hidden = true;
    els.categorySelect.value = "all";
    updateTabState();
    applyFilters();
  }

  function setCategory(cat) {
    state.category = cat;
    ensureCategoryOption(cat);
    els.categorySelect.value = cat;
    applyFilters();
    scrollToResults();
  }

  function scrollToResults() {
    const top = els.grid.getBoundingClientRect().top + window.scrollY - 150;
    if (window.scrollY > top + 20) window.scrollTo({ top, behavior: "smooth" });
  }

  function renderActiveRow() {
    const frag = document.createDocumentFragment();
    const add = (type, label) => {
      const pill = document.createElement("span");
      pill.className = "filter-pill";
      pill.append(document.createTextNode(label));
      const btn = document.createElement("button");
      btn.type = "button";
      btn.dataset.remove = type;
      btn.setAttribute("aria-label", `移除筛选：${label}`);
      btn.innerHTML =
        '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m6 6 12 12M18 6 6 18"/></svg>';
      pill.appendChild(btn);
      frag.appendChild(pill);
    };

    if (state.query.trim()) add("query", `搜索：${state.query.trim()}`);
    if (state.source !== "all") add("source", `来源：${sourceName(state.source)}`);
    if (state.category !== "all") {
      add("category", `分类：${categoryLabel(state.category)}`);
    }
    els.activeRow.replaceChildren(frag);
    const hasFilters =
      Boolean(state.query.trim()) ||
      state.source !== "all" ||
      state.category !== "all";
    els.resetFilters.hidden = !hasFilters;
  }

  // ------------------------------------------------------------ rendering
  function frameLayout(pet) {
    return FRAME_LAYOUT[pet.source] || { cols: 1, rows: 1 };
  }

  function makeThumb(pet, large) {
    const layout = frameLayout(pet);
    const thumb = document.createElement("div");
    thumb.className = `thumb c${layout.cols}`;
    if (large) thumb.classList.add("lg");
    thumb.style.setProperty("--cols", layout.cols);
    thumb.style.setProperty("--rows", layout.rows);

    const img = document.createElement("img");
    img.alt = `${pet.name} 精灵图`;
    img.loading = large ? "eager" : "lazy";
    img.decoding = "async";
    img.draggable = false;
    img.referrerPolicy = "no-referrer";
    img.dataset.sprite = pet.sprite;
    img.dataset.source = pet.source;
    img.addEventListener("load", onThumbLoad);
    img.addEventListener("error", onThumbError);
    img.src = pet.preview || pet.sprite;
    thumb.appendChild(img);
    return thumb;
  }

  function onThumbLoad(event) {
    const img = event.currentTarget;
    const thumb = img.closest(".thumb");
    if (!thumb || !img.naturalWidth || !img.naturalHeight) return;
    const cols = Number(thumb.style.getPropertyValue("--cols")) || 1;
    if (cols !== 8) return;
    // Full sprite atlases use 8 columns of 192x208 cells; derive the real row
    // count so sheets with an extra animation row (e.g. 8x11) are cropped right.
    const rows = Math.max(
      1,
      Math.round((img.naturalHeight * 1536) / (img.naturalWidth * 208))
    );
    thumb.style.setProperty("--rows", rows);
  }

  function onThumbError(event) {
    const img = event.currentTarget;
    const thumb = img.closest(".thumb");
    if (!thumb) return;
    if (!img.dataset.fallback && img.dataset.sprite && img.src !== img.dataset.sprite) {
      img.dataset.fallback = "1";
      const layout = FALLBACK_SHEET_LAYOUT;
      thumb.classList.remove("c1", "c6", "c8");
      thumb.classList.add(`c${layout.cols}`);
      thumb.style.setProperty("--cols", layout.cols);
      thumb.style.setProperty("--rows", layout.rows);
      img.src = img.dataset.sprite;
      return;
    }
    thumb.classList.add("noimg");
    img.remove();
  }

  function makeChip(cat, extraClass) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "chip" + (extraClass ? ` ${extraClass}` : "");
    btn.dataset.category = cat;
    btn.textContent = categoryLabel(cat);
    btn.title = `筛选分类：${cat}`;
    return btn;
  }

  function renderCard(pet) {
    const card = document.createElement("article");
    card.className = "card";
    card.dataset.key = cardKey(pet);
    card.dataset.source = pet.source;

    const thumbBtn = document.createElement("button");
    thumbBtn.type = "button";
    thumbBtn.className = "thumb-btn";
    thumbBtn.dataset.action = "preview";
    thumbBtn.title = "点击查看大图";
    thumbBtn.setAttribute("aria-label", `查看 ${pet.name} 的精灵图`);
    thumbBtn.appendChild(makeThumb(pet, false));

    const body = document.createElement("div");
    body.className = "card-body";

    const top = document.createElement("div");
    top.className = "card-top";
    const name = document.createElement("h2");
    name.className = "pet-name";
    name.textContent = pet.name;
    name.title = pet.name;
    const badge = document.createElement("span");
    badge.className = `badge ${pet.source}`;
    badge.textContent = sourceShortName(pet.source);
    badge.title = sourceName(pet.source);
    top.append(name, badge);

    const cats = pet.categories || [];
    const catList = document.createElement("div");
    catList.className = "cat-list";
    if (cats.length === 0) {
      const none = document.createElement("span");
      none.className = "chip more";
      none.textContent = "未分类";
      catList.appendChild(none);
    } else {
      const visible = cats.slice(0, 3);
      for (const cat of visible) {
        const { group } = splitCategory(cat);
        catList.appendChild(makeChip(cat, `type-${group}`));
      }
      if (cats.length > visible.length) {
        const more = document.createElement("span");
        more.className = "chip more";
        more.textContent = `+${cats.length - visible.length}`;
        more.title = cats.slice(visible.length).join(" · ");
        catList.appendChild(more);
      }
    }

    const actions = document.createElement("div");
    actions.className = "actions";

    const open = document.createElement("a");
    open.className = "btn primary open";
    open.href = pet.url;
    open.target = "_blank";
    open.rel = "noopener noreferrer";
    open.innerHTML =
      '打开页面<svg class="btn-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M14 3h7v7"/><path d="M10 14 21 3"/><path d="M21 14v5a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5"/></svg>';

    const copyUrl = document.createElement("button");
    copyUrl.type = "button";
    copyUrl.className = "btn";
    copyUrl.dataset.action = "copy-url";
    copyUrl.textContent = "复制地址";
    copyUrl.title = pet.url;

    actions.append(open, copyUrl);
    body.append(top, catList, actions);
    card.append(thumbBtn, body);
    return card;
  }

  function renderNextPage() {
    if (state.rendered >= state.filtered.length) {
      updateResultsState();
      return;
    }
    const slice = state.filtered.slice(state.rendered, state.rendered + PAGE_SIZE);
    const frag = document.createDocumentFragment();
    for (const pet of slice) frag.appendChild(renderCard(pet));
    els.grid.appendChild(frag);
    state.rendered += slice.length;
    updateResultsState();
  }

  function updateResultsState() {
    const total = state.filtered.length;
    const remaining = total - state.rendered;

    if (total === 0) {
      els.resultsInfo.textContent = "没有匹配的宠物";
    } else if (remaining > 0) {
      els.resultsInfo.textContent = `共 ${total.toLocaleString()} 只 · 已显示 ${state.rendered.toLocaleString()} 只`;
    } else {
      els.resultsInfo.textContent = `共 ${total.toLocaleString()} 只 · 已全部显示`;
    }

    els.emptyState.hidden = total !== 0;
    els.grid.hidden = total === 0;
    els.loadMore.hidden = remaining === 0;
    els.loadMore.textContent = `加载更多（还有 ${remaining.toLocaleString()} 只）`;
    els.endNote.hidden = remaining !== 0 || total === 0;
    els.endCount.textContent = total.toLocaleString();
  }

  // ---------------------------------------------------------------- modal
  function openModal(pet) {
    state.lastFocus = document.activeElement;
    els.modalTitle.textContent = pet.name;
    els.modalSource.textContent = sourceName(pet.source);
    els.modalSource.className = `badge ${pet.source}`;

    const catsFrag = document.createDocumentFragment();
    const cats = pet.categories || [];
    if (cats.length === 0) {
      const none = document.createElement("span");
      none.className = "chip more";
      none.textContent = "未分类";
      catsFrag.appendChild(none);
    } else {
      for (const cat of cats) {
        const { group } = splitCategory(cat);
        catsFrag.appendChild(makeChip(cat, `type-${group}`));
      }
    }
    els.modalCats.replaceChildren(catsFrag);

    els.modalUrl.value = pet.url;
    els.modalSprite.value = pet.sprite;
    els.modalOpen.href = pet.url;
    els.modalSpriteLink.href = pet.sprite;

    els.modalThumb.replaceChildren(makeThumb(pet, true));
    els.modal.hidden = false;
    document.body.style.overflow = "hidden";
    els.modal.querySelector(".modal-close").focus();
  }

  function closeModal() {
    if (els.modal.hidden) return;
    els.modal.hidden = true;
    document.body.style.overflow = "";
    if (state.lastFocus && typeof state.lastFocus.focus === "function") {
      state.lastFocus.focus();
    }
  }

  // --------------------------------------------------------------- copy
  async function copyText(text, successMessage) {
    if (!text) return;
    let copied = false;
    if (navigator.clipboard && window.isSecureContext) {
      try {
        await navigator.clipboard.writeText(text);
        copied = true;
      } catch (error) {
        // Clipboard API can reject without focus/permission; fall back below.
      }
    }
    if (!copied) {
      try {
        const ta = document.createElement("textarea");
        ta.value = text;
        ta.readOnly = true;
        ta.style.position = "fixed";
        ta.style.top = "0";
        ta.style.left = "0";
        ta.style.opacity = "0";
        document.body.appendChild(ta);
        ta.select();
        ta.setSelectionRange(0, text.length);
        copied = document.execCommand("copy");
        ta.remove();
      } catch (error) {
        copied = false;
      }
    }
    showToast(copied ? successMessage || "已复制" : "复制失败，请手动复制");
  }

  function showToast(message) {
    els.toast.textContent = message;
    els.toast.classList.add("show");
    clearTimeout(state.toastTimer);
    state.toastTimer = window.setTimeout(() => {
      els.toast.classList.remove("show");
    }, 1800);
  }

  // -------------------------------------------------------------- events
  function bindEvents() {
    els.search.addEventListener("input", () => {
      const value = els.search.value;
      els.clearSearch.hidden = !value;
      clearTimeout(state.searchTimer);
      state.searchTimer = window.setTimeout(() => {
        state.query = value;
        applyFilters();
      }, 150);
    });

    els.clearSearch.addEventListener("click", () => {
      els.search.value = "";
      els.clearSearch.hidden = true;
      state.query = "";
      applyFilters();
      els.search.focus();
    });

    els.categorySelect.addEventListener("change", () => {
      state.category = els.categorySelect.value;
      applyFilters();
    });

    els.sourceTabs.addEventListener("click", (event) => {
      const tab = event.target.closest(".tab");
      if (!tab || tab.disabled) return;
      state.source = tab.dataset.source;
      updateTabState();
      applyFilters();
    });

    els.resetFilters.addEventListener("click", resetFilters);
    els.emptyReset.addEventListener("click", resetFilters);

    els.activeRow.addEventListener("click", (event) => {
      const btn = event.target.closest("[data-remove]");
      if (!btn) return;
      const type = btn.dataset.remove;
      if (type === "query") {
        state.query = "";
        els.search.value = "";
        els.clearSearch.hidden = true;
      } else if (type === "source") {
        state.source = "all";
        updateTabState();
      } else if (type === "category") {
        state.category = "all";
        els.categorySelect.value = "all";
      }
      applyFilters();
    });

    els.loadMore.addEventListener("click", renderNextPage);

    els.grid.addEventListener("click", (event) => {
      const chip = event.target.closest("[data-category]");
      if (chip) {
        setCategory(chip.dataset.category);
        return;
      }
      const action = event.target.closest("[data-action]");
      if (!action) return;
      const card = action.closest(".card");
      if (!card) return;
      const pet = state.byKey.get(card.dataset.key);
      if (!pet) return;
      if (action.dataset.action === "preview") openModal(pet);
      else if (action.dataset.action === "copy-url") {
        copyText(pet.url, "已复制页面地址");
      }
    });

    els.modalCats.addEventListener("click", (event) => {
      const chip = event.target.closest("[data-category]");
      if (!chip) return;
      closeModal();
      setCategory(chip.dataset.category);
    });

    els.modal.addEventListener("click", (event) => {
      if (event.target.closest("[data-close-modal]")) {
        closeModal();
        return;
      }
      const copyBtn = event.target.closest("[data-copy-target]");
      if (copyBtn) {
        const input = $(copyBtn.dataset.copyTarget);
        if (input) {
          input.select();
          copyText(input.value, copyBtn.dataset.copyTarget === "modalUrl" ? "已复制页面地址" : "已复制精灵图地址");
        }
      }
    });

    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && !els.modal.hidden) closeModal();
    });

    const observer = new IntersectionObserver(
      (entries) => {
        if (!entries.some((entry) => entry.isIntersecting)) return;
        if (state.rendered < state.filtered.length) renderNextPage();
      },
      { rootMargin: "600px 0px" }
    );
    observer.observe(els.sentinel);
  }

  function escapeHtml(value) {
    return String(value)
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#39;");
  }
})();
