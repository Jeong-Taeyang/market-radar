/* ════════════════════════════════════════════════════════════════
   마켓레이더 v2 — 화면 로직
   ════════════════════════════════════════════════════════════════ */

const DATA = "data";
const ARCHIVE_PAGE = 12;

const ORDER = [
  "sp500", "nasdaq", "dow", "vix", "dxy", "us10y", "usdjpy",
  "kospi", "kosdaq", "usd_krw", "jpy_krw",
  "gold", "wti", "btc",
];

const LABELS = {
  sp500: "S&P 500", nasdaq: "나스닥", dow: "다우존스", vix: "VIX",
  dxy: "달러인덱스", us10y: "미국 10년물", usdjpy: "USD/JPY",
  kospi: "KOSPI", kosdaq: "KOSDAQ", usd_krw: "원/달러", jpy_krw: "원/엔(100엔)",
  gold: "금", wti: "WTI 원유", btc: "비트코인",
};

const PERSONAS = [
  { key: "bull", icon: "🐂", label: "강세론자" },
  { key: "bear", icon: "🦉", label: "신중론자" },
  { key: "quant", icon: "📐", label: "퀀트" },
  { key: "buffett", icon: "🎩", label: "버핏" },
];

const state = {
  summary: null,
  news: null,
  reports: [],
  shown: 0,
  detail: null,
  persona: null,
  detailSeq: 0,
};

const $ = (id) => document.getElementById(id);

/* ── 유틸 ─────────────────────────────────────────────── */

function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function safeUrl(url) {
  const value = String(url ?? "").trim();
  return /^https?:\/\//i.test(value) ? value : "#";
}

function directionClass(change) {
  const n = parseFloat(String(change ?? "").replace(/[^0-9.+-]/g, ""));
  if (!Number.isFinite(n) || n === 0) return "flat";
  return n > 0 ? "up" : "down";
}

function arrow(change) {
  const d = directionClass(change);
  return d === "up" ? "▲" : d === "down" ? "▼" : "━";
}

function formatDateKR(iso) {
  const d = new Date(`${iso}T00:00:00`);
  if (Number.isNaN(d.getTime())) return iso;
  const wd = "일월화수목금토"[d.getDay()];
  return `${d.getFullYear()}년 ${d.getMonth() + 1}월 ${d.getDate()}일 (${wd})`;
}

function formatShortDate(iso) {
  const d = new Date(`${iso}T00:00:00`);
  if (Number.isNaN(d.getTime())) return iso;
  return `${d.getMonth() + 1}.${String(d.getDate()).padStart(2, "0")}`;
}

// KCIF 제목 앞의 [11.28] 같은 날짜 표기는 배지와 중복되므로 떼어낸다.
function cleanTitle(title) {
  return String(title || "").replace(/^\[\s*\d{1,2}\.\d{1,2}\s*\]\s*/, "").trim();
}

function timeAgo(iso) {
  if (!iso) return "";
  const t = new Date(iso);
  if (Number.isNaN(t.getTime())) return "";
  const diff = (Date.now() - t.getTime()) / 1000;
  if (diff < 0) return "방금";
  if (diff < 3600) return `${Math.max(1, Math.round(diff / 60))}분 전`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}시간 전`;
  if (diff < 86400 * 7) return `${Math.floor(diff / 86400)}일 전`;
  return `${t.getMonth() + 1}.${t.getDate()}`;
}

async function fetchJSON(path) {
  const res = await fetch(path, { cache: "no-cache" });
  if (!res.ok) throw new Error(`${path} ${res.status}`);
  return res.json();
}

/* ── 초기화 ───────────────────────────────────────────── */

document.addEventListener("DOMContentLoaded", () => {
  buildChips();
  initSectionNav();
  wireEvents();
  loadAll();
});

/* ── 상단 고정 섹션 메뉴 ─────────────────────────────── */

const SECTION_IDS = ["summary-section", "chart-section", "news-section", "archive-section"];

const navState = {
  links: [],
  stickyH: 0,
  frame: 0,
};

function initSectionNav() {
  const bar = $("section-nav");
  if (!bar) return;

  navState.links = Array.from(bar.querySelectorAll(".section-nav-link"));
  navState.links.forEach((link) => {
    link.addEventListener("click", () => scrollToSection(link.dataset.target));
  });

  syncStickyHeights();
  updateActiveSection();

  window.addEventListener("resize", () => {
    syncStickyHeights();
    updateActiveSection();
  });
  window.addEventListener("scroll", () => {
    if (navState.frame) return;
    navState.frame = requestAnimationFrame(() => {
      navState.frame = 0;
      updateActiveSection();
    });
  }, { passive: true });

  // 웹폰트 로딩 등으로 헤더·메뉴 높이가 바뀌면 다시 맞춘다.
  if ("ResizeObserver" in window) {
    const observer = new ResizeObserver(() => syncStickyHeights());
    observer.observe(document.querySelector(".site-header"));
    observer.observe(bar);
  }
}

// 헤더 바로 아래에 메뉴를 붙이고, 두 바를 합친 높이를 scroll-margin 기준으로 공유한다.
function syncStickyHeights() {
  const header = document.querySelector(".site-header");
  const bar = $("section-nav");
  if (!header || !bar) return;

  const headerH = header.offsetHeight;
  bar.style.top = `${headerH}px`;
  navState.stickyH = headerH + bar.offsetHeight;
  document.documentElement.style.setProperty("--sticky-h", `${navState.stickyH}px`);
}

function scrollToSection(id) {
  const target = $(id);
  if (!target) return;

  const top = target.getBoundingClientRect().top + window.scrollY - navState.stickyH - 12;
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  window.scrollTo({ top: Math.max(0, Math.round(top)), behavior: reduce ? "auto" : "smooth" });
  setActiveSection(id);
}

function setActiveSection(id) {
  navState.links.forEach((link) => {
    const on = link.dataset.target === id;
    link.classList.toggle("active", on);
    if (on) link.setAttribute("aria-current", "true");
    else link.removeAttribute("aria-current");
  });
}

function updateActiveSection() {
  if (!navState.links.length) return;
  if ($("section-nav").classList.contains("hidden")) return;

  // 고정 바 바로 아래로 들어온 섹션을 지금 보고 있는 곳으로 본다.
  const pad = Math.min(window.innerHeight * 0.2, 120);
  const line = window.scrollY + navState.stickyH + pad;
  let active = SECTION_IDS[0];

  SECTION_IDS.forEach((id) => {
    const el = $(id);
    if (!el) return;
    if (el.getBoundingClientRect().top + window.scrollY <= line) active = id;
  });

  // 맨 아래까지 내려가면 마지막 섹션을 가리킨다.
  if (window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 2) {
    active = SECTION_IDS[SECTION_IDS.length - 1];
  }

  setActiveSection(active);
}

async function loadAll() {
  await Promise.allSettled([loadSummary(), loadNews(), loadReports()]);
  ChartPanel.show("sp500", "1Y");
  handleRoute();
}

/* ── 상단 요약 ─────────────────────────────────────────── */

async function loadSummary() {
  try {
    const summary = await fetchJSON(`${DATA}/summary.json`);
    state.summary = summary;

    $("hero-date").textContent = `${formatDateKR(summary.trade_date)} 시장`;
    const hhmm = (summary.updated_at || "").match(/\d{2}:\d{2}/);
    $("summary-note").textContent = summary.note
      ? `${summary.note}${hhmm ? ` · ${hhmm[0]} KST 업데이트` : ""}`
      : (summary.updated_at || "");
    $("header-updated").textContent = summary.updated_at
      ? `${summary.updated_at.replace(/^\d{4}-/, "").replace(" KST", "")} 기준`
      : "";

    ChartPanel.setMeta(buildMeta(summary));
    renderSummary(summary);
  } catch (err) {
    $("summary-groups").innerHTML =
      `<p class="empty-note">시장 요약을 불러오지 못했습니다. 잠시 후 새로고침해 주세요.</p>`;
    $("summary-note").textContent = "";
  }
}

function buildMeta(summary) {
  const meta = {};
  (summary.groups || []).forEach((group) => {
    group.items.forEach((item) => {
      meta[item.key] = { label: item.label, value: item.value, change: item.change };
    });
  });
  return meta;
}

function renderSummary(summary) {
  const host = $("summary-groups");
  host.innerHTML = (summary.groups || []).map((group) => {
    const rows = group.items.map((item) => {
      if (item.suspect) {
        return `
          <button type="button" class="sum-row is-suspect" data-key="${item.key}" disabled>
            <span class="sum-label">${escapeHtml(item.label)}</span>
            <span class="sum-value">확인중</span>
            <span class="sum-change flat">—</span>
          </button>`;
      }
      const dir = directionClass(item.change);
      return `
        <button type="button" class="sum-row" data-key="${item.key}" title="${escapeHtml(item.label)} 차트 보기">
          <span class="sum-label">${escapeHtml(item.label)}</span>
          <span class="sum-value">${escapeHtml(item.value)}</span>
          <span class="sum-change ${dir}">${arrow(item.change)} ${escapeHtml(item.change)}</span>
        </button>`;
    }).join("");

    return `
      <div class="group-card">
        <div class="group-head">
          <span class="group-title">${escapeHtml(group.label)}</span>
          <span class="group-count">${group.items.length}</span>
        </div>
        <div class="group-items">${rows}</div>
      </div>`;
  }).join("");

  host.querySelectorAll(".sum-row[data-key]").forEach((row) => {
    row.addEventListener("click", () => selectIndicator(row.dataset.key));
  });
}

/* ── 지표 칩 ──────────────────────────────────────────── */

function buildChips() {
  const host = $("chart-chips");
  host.innerHTML = ORDER.map((key) => `
    <button type="button" class="chip" data-key="${key}" aria-pressed="false">
      ${escapeHtml(LABELS[key])}
    </button>`).join("");

  host.querySelectorAll(".chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      ChartPanel.show(chip.dataset.key, ChartPanel.current.period);
    });
  });
}

function selectIndicator(key) {
  const go = () => {
    ChartPanel.show(key, ChartPanel.current.period);
    const section = $("chart-section");
    if (section) section.scrollIntoView({ behavior: "smooth", block: "start" });
  };
  if (location.hash && location.hash !== "#/" && location.hash !== "#") {
    location.hash = "#/";
    setTimeout(go, 80);
  } else {
    go();
  }
}

/* ── 뉴스 ─────────────────────────────────────────────── */

async function loadNews() {
  try {
    const news = await fetchJSON(`${DATA}/news.json`);
    state.news = news;
    $("news-updated").textContent = news.updated_at
      ? `업데이트 ${news.updated_at.replace(/^\d{4}-/, "").replace(" KST", "")}`
      : "";

    if (news.kcif && news.kcif.url) {
      const card = $("kcif-card");
      card.href = news.kcif.url;
      $("kcif-title").textContent = news.kcif.title || "국제금융속보 보기";
      card.classList.remove("hidden");
    }

    const items = news.items || [];
    if (!items.length) {
      $("news-list").innerHTML = "";
      $("news-empty").classList.remove("hidden");
      return;
    }
    $("news-list").innerHTML = items.map(newsItemHTML).join("");
  } catch (err) {
    $("news-list").innerHTML = "";
    $("news-empty").classList.remove("hidden");
  }
}

function newsItemHTML(item) {
  return `
    <li class="news-item">
      <a class="news-link" href="${escapeHtml(safeUrl(item.link))}" target="_blank" rel="noopener noreferrer">
        <span class="news-source" title="${escapeHtml(item.source || "뉴스")}">${escapeHtml(item.source || "뉴스")}</span>
        <span class="news-title">${escapeHtml(item.title)}</span>
        <span class="news-time">${escapeHtml(timeAgo(item.published))}</span>
      </a>
    </li>`;
}

/* ── 일별 브리핑 목록 ─────────────────────────────────── */

async function loadReports() {
  try {
    const data = await fetchJSON(`${DATA}/reports.json`);
    state.reports = Array.isArray(data.reports) ? data.reports : [];
    state.shown = 0;

    if (!state.reports.length) {
      $("archive-grid").innerHTML = `<p class="empty-note">아직 브리핑이 없습니다.</p>`;
      return;
    }

    const first = state.reports[0].date;
    const last = state.reports[state.reports.length - 1].date;
    $("archive-count").textContent =
      `총 ${state.reports.length}일 · ${formatShortDate(last)} ~ ${formatShortDate(first)}`;

    renderArchive();
  } catch (err) {
    $("archive-grid").innerHTML = `<p class="empty-note">브리핑 목록을 불러오지 못했습니다.</p>`;
  }
}

function renderArchive() {
  const grid = $("archive-grid");
  const slice = state.reports.slice(0, state.shown + ARCHIVE_PAGE);
  state.shown = slice.length;

  grid.innerHTML = slice.map((report) => {
    const miniKeys = ["sp500", "kospi", "wti", "usd_krw"];
    const mini = miniKeys.map((key) => {
      const q = report.market_data?.[key];
      const value = q ? q.value : "—";
      return `<span>${LABELS[key]} <b>${escapeHtml(value)}</b></span>`;
    }).join("");

    return `
      <button type="button" class="archive-card" data-date="${report.date}">
        <span class="archive-top">
          <span class="archive-date">${formatShortDate(report.date)}</span>
          ${report.has_ai ? `<span class="archive-ai">AI</span>` : ""}
        </span>
        <span class="archive-title">${escapeHtml(cleanTitle(report.title) || "글로벌 시장 브리핑")}</span>
        <span class="archive-mini">${mini}</span>
      </button>`;
  }).join("");

  grid.querySelectorAll(".archive-card").forEach((card) => {
    card.addEventListener("click", () => { location.hash = `#/d/${card.dataset.date}`; });
  });

  $("load-more").classList.toggle("hidden", state.shown >= state.reports.length);
}

/* ── 라우팅 ───────────────────────────────────────────── */

function handleRoute() {
  const match = location.hash.match(/^#\/d\/(\d{4}-\d{2}-\d{2})$/);
  if (match) {
    openDetail(match[1]);
  } else {
    showHome();
  }
}

function showHome() {
  $("detail-view").classList.add("hidden");
  $("home-view").classList.remove("hidden");
  $("section-nav").classList.remove("hidden");
  syncStickyHeights();
  updateActiveSection();
  document.title = "마켓레이더 — 글로벌 시장 브리핑";
}

async function openDetail(date) {
  $("home-view").classList.add("hidden");
  $("section-nav").classList.add("hidden");
  syncStickyHeights();
  const detail = $("detail-view");
  detail.classList.remove("hidden");
  window.scrollTo({ top: 0 });

  const seq = ++state.detailSeq;

  const index = state.reports.findIndex((r) => r.date === date);
  const entry = index >= 0 ? state.reports[index] : null;

  $("detail-date").textContent = formatDateKR(date);
  $("detail-title").textContent = cleanTitle(entry?.title) || "불러오는 중…";
  $("detail-source").classList.add("hidden");
  $("market-grid").innerHTML = "";
  $("ai-panel").classList.add("hidden");
  $("detail-news-panel").classList.add("hidden");

  const prevBtn = $("prev-day");
  const nextBtn = $("next-day");
  prevBtn.disabled = index < 0 || index + 1 >= state.reports.length;
  nextBtn.disabled = index <= 0;
  prevBtn.dataset.date = index >= 0 ? state.reports[index + 1]?.date || "" : "";
  nextBtn.dataset.date = index > 0 ? state.reports[index - 1]?.date || "" : "";

  if (index < 0) {
    $("detail-title").textContent = "브리핑을 찾을 수 없습니다.";
    document.title = "브리핑을 찾을 수 없습니다 — 마켓레이더";
    return;
  }

  try {
    const report = await fetchJSON(`${DATA}/${date}.json`);
    if (seq !== state.detailSeq) return;      // 빠르게 다른 날짜로 이동한 경우 이전 응답 무시
    state.detail = report;
    renderDetail(report, entry);
    document.title = `${cleanTitle(entry?.title || report.title) || date} — 마켓레이더`;
  } catch (err) {
    if (seq !== state.detailSeq) return;
    $("detail-title").textContent = "이 날짜의 브리핑을 불러오지 못했습니다.";
  }
}

function renderDetail(report, entry) {
  const title = cleanTitle(report.title || entry?.title);
  if (title) {
    $("detail-title").textContent = title;
    document.title = `${title} — 마켓레이더`;
  }

  const source = $("detail-source");
  if (report.source_url && !report.source_url.includes("listBoardMsg")) {
    source.href = report.source_url;
    source.classList.remove("hidden");
  } else {
    source.classList.add("hidden");
  }

  // 시장 지표 카드
  const market = report.market_data || {};
  $("market-grid").innerHTML = ORDER.filter((key) => market[key]).map((key) => {
    const q = market[key];
    if (q.suspect) {
      return `
        <div class="market-card flat">
          <span class="market-label">${escapeHtml(LABELS[key])}</span>
          <span class="market-value">확인중</span>
          <span class="market-change flat">자동 검증 보류</span>
        </div>`;
    }
    const dir = directionClass(q.change);
    return `
      <button type="button" class="market-card ${dir}" data-key="${key}" title="${escapeHtml(LABELS[key])} 차트 보기">
        <span class="market-label">${escapeHtml(LABELS[key])}</span>
        <span class="market-value">${escapeHtml(q.value)}</span>
        <span class="market-change ${dir}">${arrow(q.change)} ${escapeHtml(q.change)}</span>
      </button>`;
  }).join("");

  $("market-grid").querySelectorAll(".market-card[data-key]").forEach((card) => {
    card.addEventListener("click", () => selectIndicator(card.dataset.key));
  });

  // AI 분석 (있는 경우에만 표시)
  renderAi(report);

  // 이 날의 뉴스
  const news = report.news || [];
  if (news.length) {
    $("detail-news-panel").classList.remove("hidden");
    $("detail-news").innerHTML = news.slice(0, 8).map(newsItemHTML).join("");
  }
}

function formatAiText(text) {
  const lines = escapeHtml(text).split("\n");
  const kept = [];
  for (const raw of lines) {
    const line = raw.trim();
    // 마크다운 표 구분선(|---|)은 버리고, 표 행은 읽기 좋은 한 줄로 바꾼다.
    if (line.includes("|") && /^\|?[\s:|-]*-{2,}[\s:|-]*\|?$/.test(line)) continue;
    if (line.startsWith("|")) {
      const cells = line.replace(/^\|/, "").replace(/\|$/, "")
        .split("|").map((c) => c.trim()).filter(Boolean);
      if (cells.length) { kept.push(`• ${cells.join(" — ")}`); continue; }
    }
    kept.push(raw);
  }

  let html = kept.join("\n");
  html = html.replace(/^\s*&gt;\s?/gm, "");            // 인용부호(>) 제거
  html = html.replace(/^\s*#{1,4}\s*(.+)$/gm, '<span class="subhead">$1</span>');
  html = html.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
  html = html.replace(/^\s*(?:[-*_—]{3,}|\.{3,})\s*$/gm, "");
  html = html.replace(/^\s*[-•]\s+/gm, "• ");
  html = html.replace(/\n{3,}/g, "\n\n").trim();
  // 당시 생성이 중간에 끝나 저장된 글은 말줄임표로 끊김을 표시한다.
  const plain = html.replace(/<[^>]+>/g, "").trim();
  if (plain && !/[.!?。…"'”’)\]}】]$/.test(plain)) html += "…";
  return html;
}

function renderAi(report) {
  const panel = $("ai-panel");
  const tabs = $("persona-tabs");
  const body = $("ai-body");
  const badge = $("ai-badge");

  const personas = PERSONAS.filter((p) => typeof report[p.key] === "string" && report[p.key].trim());
  const ai = report.ai && typeof report.ai.text === "string" ? report.ai : null;
  const synthesis = typeof report.synthesis === "string" && report.synthesis.trim() ? report.synthesis : "";

  if (!personas.length && !ai?.text && !synthesis) {
    panel.classList.add("hidden");
    return;
  }

  panel.classList.remove("hidden");
  $("ai-title").textContent = "AI 분석";
  tabs.innerHTML = "";
  tabs.classList.add("hidden");
  badge.textContent = "";
  badge.classList.add("hidden");

  if (personas.length) {
    state.persona = state.persona && personas.some((p) => p.key === state.persona)
      ? state.persona : personas[0].key;

    tabs.classList.remove("hidden");
    tabs.innerHTML = personas.map((p) => `
      <button type="button" class="ptab ${p.key === state.persona ? "active" : ""}" data-persona="${p.key}">
        ${p.icon} ${p.label}
      </button>`).join("");

    tabs.querySelectorAll(".ptab").forEach((tab) => {
      tab.addEventListener("click", () => {
        state.persona = tab.dataset.persona;
        tabs.querySelectorAll(".ptab").forEach((t) => t.classList.toggle("active", t === tab));
        fillAiBody(report);
      });
    });
    fillAiBody(report);
    badge.textContent = "생성형 AI";
    badge.classList.remove("hidden");
  } else if (ai?.text) {
    body.innerHTML = formatAiText(ai.text)
      + (synthesis ? `<span class="subhead">종합 결론</span>${formatAiText(synthesis)}` : "");
    badge.textContent = [ai.provider, ai.model].filter(Boolean).join(" · ");
    badge.classList.remove("hidden");
  }
}

function fillAiBody(report) {
  const body = $("ai-body");
  const text = report[state.persona] || "";
  const synthesis = typeof report.synthesis === "string" ? report.synthesis : "";
  body.innerHTML = formatAiText(text)
    + (synthesis ? `<span class="subhead">종합 결론</span>${formatAiText(synthesis)}` : "");
}

/* ── 이벤트 ───────────────────────────────────────────── */

function wireEvents() {
  window.addEventListener("hashchange", handleRoute);

  $("period-tabs").querySelectorAll(".period-tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      ChartPanel.show(ChartPanel.current.key, tab.dataset.period);
    });
  });

  $("back-btn").addEventListener("click", () => { location.hash = "#/"; });

  $("load-more").addEventListener("click", renderArchive);

  $("prev-day").addEventListener("click", (event) => {
    const date = event.currentTarget.dataset.date;
    if (date) location.hash = `#/d/${date}`;
  });
  $("next-day").addEventListener("click", (event) => {
    const date = event.currentTarget.dataset.date;
    if (date) location.hash = `#/d/${date}`;
  });
}
