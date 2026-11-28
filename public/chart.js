/* ════════════════════════════════════════════════════════════════
   마켓레이더 v2 — 메인 차트 (Chart.js)
   ════════════════════════════════════════════════════════════════ */

const ChartPanel = (() => {
  let instance = null;
  let meta = {};                 // key → { label, value, change }
  let current = { key: "sp500", period: "1Y" };
  let requestSeq = 0;

  const $ = (id) => document.getElementById(id);

  function fmtNumber(v, prefix, decimals) {
    const fixed = Number(v).toLocaleString("ko-KR", {
      minimumFractionDigits: decimals,
      maximumFractionDigits: decimals,
    });
    return `${prefix || ""}${fixed}`;
  }

  function setMeta(next) {
    meta = next || {};
    updateHead();
  }

  function updateHead() {
    const m = meta[current.key] || {};
    $("chart-label").textContent = m.label || current.key.toUpperCase();
    $("chart-value").textContent = m.value || "—";
    const chg = $("chart-change");
    chg.textContent = m.change || "";
    chg.className = "chart-change " + (m.change ? directionClass(m.change) : "");
  }

  function directionClass(change) {
    const n = parseFloat(String(change).replace(/[^0-9.+-]/g, ""));
    if (!Number.isFinite(n) || n === 0) return "flat";
    return n > 0 ? "up" : "down";
  }

  function filterByPeriod(data, period) {
    if (!data || !data.length) return [];
    if (period === "ALL") return data;
    const last = new Date(data[data.length - 1].d + "T00:00:00");
    let from;
    if (period === "1M") {
      from = new Date(last); from.setMonth(from.getMonth() - 1);
    } else if (period === "YTD") {
      from = new Date(last.getFullYear(), 0, 1);
    } else if (period === "5Y") {
      from = new Date(last); from.setFullYear(from.getFullYear() - 5);
    } else {
      from = new Date(last); from.setFullYear(from.getFullYear() - 1);
    }
    const fromStr = from.toISOString().slice(0, 10);
    return data.filter((row) => row.d >= fromStr);
  }

  function renderStats(rows, prefix, decimals) {
    const values = rows.map((r) => r.v);
    const high = Math.max(...values);
    const low = Math.min(...values);
    const first = values[0];
    const last = values[values.length - 1];
    const ret = first ? ((last - first) / first) * 100 : 0;
    const cls = ret > 0 ? "up" : ret < 0 ? "down" : "flat";

    $("chart-stats").innerHTML = `
      <div class="stat-item">
        <span class="stat-label">기간 고가</span>
        <span class="stat-value">${fmtNumber(high, prefix, decimals)}</span>
      </div>
      <div class="stat-item">
        <span class="stat-label">기간 저가</span>
        <span class="stat-value">${fmtNumber(low, prefix, decimals)}</span>
      </div>
      <div class="stat-item">
        <span class="stat-label">기간 수익률</span>
        <span class="stat-value ${cls}">${ret >= 0 ? "+" : ""}${ret.toFixed(2)}%</span>
      </div>
      <div class="stat-item">
        <span class="stat-label">데이터</span>
        <span class="stat-value">${rows.length.toLocaleString("ko-KR")}일</span>
      </div>`;
  }

  function renderChart(rows, prefix, decimals, period) {
    const canvas = $("main-chart");
    const first = rows[0].v;
    const last = rows[rows.length - 1].v;
    const up = last >= first;
    const line = up ? "#F04452" : "#3182F6";
    const fill = up ? "rgba(240, 68, 82, 0.08)" : "rgba(49, 130, 246, 0.08)";

    if (instance) { instance.destroy(); instance = null; }

    const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    instance = new Chart(canvas.getContext("2d"), {
      type: "line",
      data: {
        labels: rows.map((r) => r.d),
        datasets: [{
          data: rows.map((r) => r.v),
          borderColor: line,
          borderWidth: 2,
          backgroundColor: fill,
          fill: true,
          pointRadius: 0,
          pointHoverRadius: 4,
          pointHoverBackgroundColor: line,
          pointHoverBorderColor: "#fff",
          pointHoverBorderWidth: 2,
          tension: 0.18,
        }],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: reduceMotion ? false : { duration: 260 },
        interaction: { mode: "index", intersect: false },
        layout: { padding: { top: 6, right: 2, left: 2 } },
        plugins: {
          legend: { display: false },
          tooltip: {
            backgroundColor: "#191F28",
            titleColor: "#B0B8C1",
            bodyColor: "#FFFFFF",
            padding: 10,
            cornerRadius: 8,
            displayColors: false,
            callbacks: {
              title: (items) => items[0].label,
              label: (item) => ` ${fmtNumber(item.raw, prefix, decimals)}`,
            },
          },
        },
        scales: {
          x: {
            grid: { display: false },
            border: { display: false },
            ticks: {
              color: "#8B95A1",
              font: { size: 10 },
              maxTicksLimit: 6,
              maxRotation: 0,
              autoSkip: true,
              callback(value) {
                const raw = this.getLabelForValue(value);
                const d = new Date(raw + "T00:00:00");
                if (period === "1M") return `${d.getMonth() + 1}/${d.getDate()}`;
                if (period === "YTD" || period === "1Y") return `${d.getMonth() + 1}월`;
                return `${d.getFullYear()}`;
              },
            },
          },
          y: {
            position: "right",
            grid: { color: "#F2F4F6" },
            border: { display: false },
            ticks: {
              color: "#8B95A1",
              font: { size: 10 },
              maxTicksLimit: 5,
              callback: (v) => {
                if (Math.abs(v) >= 10000) return `${(v / 1000).toFixed(0)}K`;
                return `${prefix || ""}${Number(v).toLocaleString("ko-KR", {
                  maximumFractionDigits: Math.min(decimals, 2),
                })}`;
              },
            },
          },
        },
      },
    });
  }

  async function show(key, period) {
    current = { key, period: period || current.period };
    const seq = ++requestSeq;
    updateHead();

    document.querySelectorAll("#chart-chips .chip").forEach((chip) => {
      const active = chip.dataset.key === key;
      chip.classList.toggle("active", active);
      chip.setAttribute("aria-pressed", active ? "true" : "false");
    });
    document.querySelectorAll("#period-tabs .period-tab").forEach((tab) => {
      const active = tab.dataset.period === current.period;
      tab.classList.toggle("active", active);
      tab.setAttribute("aria-pressed", active ? "true" : "false");
    });

    const stats = $("chart-stats");
    stats.innerHTML = `<div class="stat-item"><span class="stat-label">불러오는 중…</span></div>`;

    try {
      const res = await fetch(`data/historical/${key}.json`, { cache: "no-cache" });
      if (!res.ok) throw new Error(String(res.status));
      const hist = await res.json();
      if (seq !== requestSeq) return;               // 늦게 도착한 이전 요청 무시

      const rows = filterByPeriod(hist.data, current.period);
      if (!rows.length) throw new Error("empty");

      const prefix = hist.prefix || "";
      const decimals = Number.isFinite(hist.decimals) ? hist.decimals : 2;

      if (!meta[key]) {
        $("chart-label").textContent = hist.label || key;
        $("chart-value").textContent = fmtNumber(rows[rows.length - 1].v, prefix, decimals);
        $("chart-change").textContent = "";
      }
      renderChart(rows, prefix, decimals, current.period);
      renderStats(rows, prefix, decimals);
    } catch (err) {
      if (seq !== requestSeq) return;
      if (instance) { instance.destroy(); instance = null; }
      stats.innerHTML = `<div class="stat-item"><span class="stat-label">이 지표의 차트 데이터가 없습니다</span></div>`;
    }
  }

  return { setMeta, show, get current() { return { ...current }; } };
})();
