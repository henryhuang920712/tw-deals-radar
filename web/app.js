"use strict";

const state = {
  payload: null,
  activeView: "solo", // "solo" | "filtered"
  category: "all",
  budget: "all",
  query: "",
  sortBy: "score",
};

const taipeiFormatter = new Intl.DateTimeFormat("zh-TW", {
  timeZone: "Asia/Taipei",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  hour12: false,
});

function safeExternalUrl(rawUrl) {
  if (typeof rawUrl !== "string" || !rawUrl.trim()) {
    return null;
  }
  try {
    const parsed = new URL(rawUrl.trim());
    if (parsed.protocol === "https:" || parsed.protocol === "http:") {
      return parsed.href;
    }
    return null;
  } catch {
    return null;
  }
}

function formatTaipeiTime(isoText) {
  if (!isoText) {
    return "";
  }
  const date = new Date(isoText);
  if (Number.isNaN(date.getTime())) {
    return "";
  }
  return taipeiFormatter.format(date);
}

function el(tag, className, textContent) {
  const node = document.createElement(tag);
  if (className) {
    node.className = className;
  }
  if (textContent !== undefined && textContent !== null) {
    node.textContent = String(textContent);
  }
  return node;
}

function categoryMapFromPayload(payload) {
  const map = new Map();
  const cats = payload?.template?.categories || [];
  for (const cat of cats) {
    map.set(cat.id, cat);
  }
  return map;
}

function matchesFilters(deal) {
  if (state.category !== "all" && deal.category !== state.category) {
    return false;
  }
  if (state.budget !== "all") {
    const cap = Number(state.budget);
    if (deal.sale_price === null || deal.sale_price === undefined || deal.sale_price > cap) {
      return false;
    }
  }
  if (state.query) {
    const q = state.query.toLowerCase();
    const haystack = [
      deal.title,
      deal.brand,
      deal.source_name,
      ...(deal.value_reasons || []),
      deal.exclude_reason || "",
    ]
      .filter(Boolean)
      .join(" ")
      .toLowerCase();
    if (!haystack.includes(q)) {
      return false;
    }
  }
  return true;
}

function sortDeals(deals) {
  const copy = [...deals];
  if (state.sortBy === "latest") {
    copy.sort((a, b) => String(b.published_at).localeCompare(String(a.published_at)));
  } else if (state.sortBy === "price_asc") {
    copy.sort((a, b) => {
      const pa = a.sale_price ?? Number.MAX_SAFE_INTEGER;
      const pb = b.sale_price ?? Number.MAX_SAFE_INTEGER;
      if (pa !== pb) {
        return pa - pb;
      }
      return (b.score ?? 0) - (a.score ?? 0);
    });
  } else {
    copy.sort((a, b) => {
      const diff = (b.score ?? 0) - (a.score ?? 0);
      if (diff !== 0) {
        return diff;
      }
      return String(b.published_at).localeCompare(String(a.published_at));
    });
  }
  return copy;
}

function buildDealCard(deal, categoryMap) {
  const article = el("article", "deal-card");
  if (deal.tier === "super") {
    article.classList.add("is-super");
  } else if (deal.tier === "filtered") {
    article.classList.add("is-filtered");
  }

  // Meta badges
  const metaRow = el("div", "card-meta");
  const badgeGroup = el("div", "badge-group");

  if (deal.brand) {
    badgeGroup.appendChild(el("span", "badge badge-brand", deal.brand));
  }
  const catInfo = deal.category ? categoryMap.get(deal.category) : null;
  if (catInfo) {
    badgeGroup.appendChild(
      el("span", "badge", `${catInfo.icon ? catInfo.icon + " " : ""}${catInfo.name}`)
    );
  }
  if (deal.tier === "super") {
    badgeGroup.appendChild(el("span", "badge badge-super", "🔥 超值必衝"));
  } else if (deal.tier === "filtered" && deal.exclude_reason) {
    badgeGroup.appendChild(el("span", "badge badge-filtered", `已濾除：${deal.exclude_reason}`));
  }

  metaRow.appendChild(badgeGroup);
  if (deal.tier !== "filtered") {
    metaRow.appendChild(el("span", "score-pill", `CP ${deal.score}分`));
  }
  article.appendChild(metaRow);

  // Title
  article.appendChild(el("h3", "card-title", deal.title));

  // Price & discount row
  if (
    deal.sale_price !== null ||
    deal.original_price !== null ||
    deal.discount_rate !== null
  ) {
    const priceRow = el("div", "price-row");
    if (deal.sale_price !== null && deal.sale_price !== undefined) {
      priceRow.appendChild(el("span", "sale-price", `NT$${deal.sale_price}`));
    }
    if (deal.original_price !== null && deal.original_price !== undefined) {
      priceRow.appendChild(el("span", "orig-price", `原價 ${deal.original_price}元`));
    }
    if (deal.discount_rate !== null && deal.discount_rate !== undefined) {
      const fold = Math.round(deal.discount_rate * 100);
      const foldLabel = fold % 10 === 0 ? `${fold / 10}折` : `${fold}折`;
      priceRow.appendChild(el("span", "discount-chip", foldLabel));
    }
    article.appendChild(priceRow);
  }

  // Reasons list
  if (Array.isArray(deal.value_reasons) && deal.value_reasons.length > 0) {
    const ul = el("ul", "reason-list");
    for (const reason of deal.value_reasons) {
      ul.appendChild(el("li", "", reason));
    }
    article.appendChild(ul);
  }

  if (deal.ai_note) {
    article.appendChild(el("p", "ai-note", `AI 短評：${deal.ai_note}`));
  }

  // Footer with verified safe external link
  const footer = el("footer", "card-footer");
  const timeText = formatTaipeiTime(deal.published_at);
  const metaParts = [deal.source_name || "情報來源"];
  if (deal.community_score > 0) {
    metaParts.push(`${deal.community_score}推`);
  }
  if (timeText) {
    metaParts.push(timeText);
  }
  footer.appendChild(el("span", "", metaParts.join(" · ")));

  const safeHref = safeExternalUrl(deal.source_url);
  if (safeHref) {
    const link = el("a", "card-link", "查看情報 →");
    link.setAttribute("href", safeHref);
    link.setAttribute("target", "_blank");
    link.setAttribute("rel", "noopener noreferrer");
    footer.appendChild(link);
  } else {
    footer.appendChild(el("span", "", "（無可用連結）"));
  }

  article.appendChild(footer);
  return article;
}

function renderGrid(gridId, deals, categoryMap, emptyMessage) {
  const grid = document.getElementById(gridId);
  if (!deals.length) {
    grid.replaceChildren(el("p", "empty-state", emptyMessage));
    return;
  }
  const fragment = document.createDocumentFragment();
  for (const deal of deals) {
    fragment.appendChild(buildDealCard(deal, categoryMap));
  }
  grid.replaceChildren(fragment);
}

function renderCategoryPills(payload) {
  const container = document.getElementById("category-pills");
  const categories = payload?.template?.categories || [];
  const items = [{ id: "all", name: "全部品類", icon: "✨" }, ...categories];

  const fragment = document.createDocumentFragment();
  for (const cat of items) {
    const btn = el("button", "pill-btn", `${cat.icon ? cat.icon + " " : ""}${cat.name}`);
    btn.setAttribute("type", "button");
    btn.dataset.category = cat.id;
    const isActive = state.category === cat.id;
    if (isActive) {
      btn.classList.add("is-active");
    }
    btn.setAttribute("aria-pressed", String(isActive));
    btn.addEventListener("click", () => {
      state.category = cat.id;
      renderCategoryPills(state.payload);
      renderDeals();
    });
    fragment.appendChild(btn);
  }
  container.replaceChildren(fragment);
}

function renderTemplateDialog(payload) {
  const body = document.getElementById("template-dialog-body");
  const tpl = payload?.template;
  if (!tpl) {
    body.replaceChildren(el("p", "", "尚未載入模板資訊。"));
    return;
  }

  const fragment = document.createDocumentFragment();

  const descSec = el("section", "dialog-section");
  descSec.appendChild(el("h2", "", `模板：${tpl.name} (${tpl.id} v${tpl.version})`));
  descSec.appendChild(el("p", "", tpl.description));
  fragment.appendChild(descSec);

  const rulesSec = el("section", "dialog-section");
  rulesSec.appendChild(el("h2", "", "自動排除規則（非單人友善）"));
  const rulesUl = el("ul");
  for (const r of tpl.exclude_rules || []) {
    rulesUl.appendChild(el("li", "", r.label));
  }
  rulesUl.appendChild(
    el(
      "li",
      "",
      `超商 APP 寄杯買一送一：${tpl.allow_storable_bogo ? "允許（可分次領取）" : "嚴格濾除"}`
    )
  );
  rulesSec.appendChild(rulesUl);
  fragment.appendChild(rulesSec);

  const bmSec = el("section", "dialog-section");
  bmSec.appendChild(el("h2", "", "🔥 超值必衝單品基準價門檻"));
  const table = el("table", "benchmark-table");
  const thead = document.createElement("thead");
  const headerRow = document.createElement("tr");
  for (const col of ["品牌", "代表商品", "常見原價", "超值門檻"]) {
    headerRow.appendChild(el("th", "", col));
  }
  thead.appendChild(headerRow);
  table.appendChild(thead);

  const tbody = document.createElement("tbody");
  for (const bm of tpl.super_deal_benchmarks || []) {
    const tr = document.createElement("tr");
    tr.appendChild(el("td", "", bm.brand === "*" ? "泛用品牌" : bm.brand));
    tr.appendChild(el("td", "", bm.item_label));
    tr.appendChild(el("td", "", `NT$${bm.regular_price}`));
    tr.appendChild(el("td", "", `≤ NT$${bm.super_price}`));
    tbody.appendChild(tr);
  }
  table.appendChild(tbody);
  bmSec.appendChild(table);
  fragment.appendChild(bmSec);

  body.replaceChildren(fragment);
}

function renderDeals() {
  if (!state.payload) {
    return;
  }
  const categoryMap = categoryMapFromPayload(state.payload);
  const superSection = document.getElementById("super-section");
  const goodSection = document.getElementById("good-section");
  const filteredSection = document.getElementById("filtered-section");

  if (state.activeView === "solo") {
    superSection.hidden = false;
    goodSection.hidden = false;
    filteredSection.hidden = true;

    const superList = sortDeals((state.payload.super_deals || []).filter(matchesFilters));
    const goodList = sortDeals((state.payload.good_deals || []).filter(matchesFilters));

    renderGrid(
      "super-grid",
      superList,
      categoryMap,
      "目前篩選條件下尚無命中「超值必衝」的優惠，可放寬預算或切換品類查看。"
    );
    renderGrid(
      "good-grid",
      goodList,
      categoryMap,
      "目前篩選條件下沒有其他單人可用優惠。"
    );
  } else {
    superSection.hidden = true;
    goodSection.hidden = true;
    filteredSection.hidden = false;

    const filteredList = sortDeals((state.payload.filtered_deals || []).filter(matchesFilters));
    renderGrid(
      "filtered-grid",
      filteredList,
      categoryMap,
      "目前篩選條件下沒有被濾除的項目。"
    );
  }
}

function setupControls() {
  const tabSolo = document.getElementById("tab-solo");
  const tabFiltered = document.getElementById("tab-filtered");
  const searchInput = document.getElementById("search-input");
  const sortSelect = document.getElementById("sort-select");
  const budgetButtons = document.querySelectorAll("#budget-pills .pill-btn");

  const setView = (view) => {
    state.activeView = view;
    const isSolo = view === "solo";
    tabSolo.classList.toggle("is-active", isSolo);
    tabSolo.setAttribute("aria-pressed", String(isSolo));
    tabFiltered.classList.toggle("is-active", !isSolo);
    tabFiltered.setAttribute("aria-pressed", String(!isSolo));
    renderDeals();
  };

  tabSolo.addEventListener("click", () => setView("solo"));
  tabFiltered.addEventListener("click", () => setView("filtered"));

  searchInput.addEventListener("input", (event) => {
    state.query = event.target.value.trim();
    renderDeals();
  });

  sortSelect.addEventListener("change", (event) => {
    state.sortBy = event.target.value;
    renderDeals();
  });

  for (const btn of budgetButtons) {
    btn.addEventListener("click", () => {
      state.budget = btn.dataset.budget || "all";
      for (const sibling of budgetButtons) {
        const active = sibling === btn;
        sibling.classList.toggle("is-active", active);
        sibling.setAttribute("aria-pressed", String(active));
      }
      renderDeals();
    });
  }

  // Template dialog open/close and fallback light-dismiss per Modern Web Guidance
  const dialog = document.getElementById("template-dialog");
  const openBtn = document.getElementById("open-template-btn");
  openBtn.addEventListener("click", () => {
    if (typeof dialog.showModal === "function") {
      dialog.showModal();
    }
  });
  dialog.addEventListener("close", () => {
    dialog.returnValue = "";
  });

  if (!("closedBy" in HTMLDialogElement.prototype)) {
    const isOutside = (e) => {
      const rect = dialog.getBoundingClientRect();
      return (
        e.clientX < rect.left ||
        e.clientX > rect.right ||
        e.clientY < rect.top ||
        e.clientY > rect.bottom
      );
    };
    let pressedOutside = false;
    dialog.addEventListener("pointerdown", (e) => {
      pressedOutside = isOutside(e);
    });
    dialog.addEventListener("pointerup", (e) => {
      if (pressedOutside && isOutside(e)) {
        dialog.close();
      }
    });
  }
}

async function initDashboard() {
  setupControls();
  const statusBanner = document.getElementById("status-banner");

  try {
    const resp = await fetch("./data/deals.json", { cache: "no-store" });
    if (!resp.ok) {
      throw new Error(`HTTP ${resp.status}`);
    }
    const payload = await resp.json();
    state.payload = payload;

    const tpl = payload.template || {};
    document.getElementById("template-name").textContent = tpl.name || "小資族單人";

    const modeBadge = document.getElementById("analysis-mode-badge");
    modeBadge.textContent = String(payload.analysis_mode || "").startsWith("llm:")
      ? "雙模式：規則＋AI精修"
      : "規則＋基準價表";

    const updatedText = formatTaipeiTime(payload.generated_at);
    document.getElementById("updated-at").textContent = updatedText
      ? `最後更新：${updatedText} (台灣時間)`
      : "";

    const stats = payload.stats || {};
    document.getElementById("kpi-super").textContent = String(stats.super_count ?? 0);
    document.getElementById("kpi-good").textContent = String(stats.good_count ?? 0);
    document.getElementById("kpi-filtered").textContent = String(stats.filtered_count ?? 0);
    document.getElementById("kpi-raw").textContent = String(stats.raw_posts ?? 0);

    renderCategoryPills(payload);
    renderTemplateDialog(payload);
    renderDeals();
    statusBanner.hidden = true;
  } catch (err) {
    statusBanner.hidden = false;
    statusBanner.textContent =
      "無法讀取優惠資料（web/data/deals.json），請先執行抓取管線或確認靜態伺服器路徑。";
    // Avoid logging sensitive objects; brief diagnostic message only.
    console.warn("Failed to load deals payload:", err instanceof Error ? err.message : "unknown");
  }
}

document.addEventListener("DOMContentLoaded", initDashboard);
