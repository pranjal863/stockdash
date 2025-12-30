// static/predictor.js

const $ = id => document.getElementById(id);

const searchInput = $('predictSearch');
const suggestionsBox = $('predictSuggestions');
const runBtn = $('btnRunPredict');
const horizonSelect = $('predictHorizon');

const k_ticker = $('p_ticker');
const k_close = $('p_last');
const k_pred = $('p_pred');
const k_dir = $('p_dir');
const modelStatus = $('modelStatus');

let predictChart = null;
let selectedTicker = null;

function fmt(n, d = 2) {
  return n === null || n === undefined
    ? '—'
    : Number(n).toLocaleString(undefined, { maximumFractionDigits: d });
}

/* ================= SEARCH ================= */

let searchTimer = null;

searchInput.addEventListener('input', e => {
  const q = e.target.value.trim();
  clearTimeout(searchTimer);
  if (!q) {
    suggestionsBox.style.display = 'none';
    return;
  }
  searchTimer = setTimeout(async () => {
    const res = await fetch(`/api/search?q=${encodeURIComponent(q)}&max=8`);
    const items = await res.json();
    renderSuggestions(items);
  }, 200);
});

function renderSuggestions(items) {
  suggestionsBox.innerHTML = '';
  if (!items || !items.length) {
    suggestionsBox.style.display = 'none';
    return;
  }
  items.forEach(it => {
    const b = document.createElement('button');
    b.innerHTML = `<strong>${it.symbol}</strong><br><span style="opacity:.7">${it.name}</span>`;
    b.onclick = () => {
      searchInput.value = it.symbol;
      selectedTicker = it.symbol;
      suggestionsBox.style.display = 'none';
      loadHistory(it.symbol);
    };
    suggestionsBox.appendChild(b);
  });
  suggestionsBox.style.display = 'block';
}

/* ================= LOAD HISTORY ================= */

async function loadHistory(symbol) {
  selectedTicker = symbol.toUpperCase();
  k_ticker.textContent = selectedTicker;

  const res = await fetch(`/api/history/${symbol}?period=2y&interval=1d`);
  const json = await res.json();
  if (!res.ok || !json.history?.length) return;

  const close = json.history.map(r => r.Close);
  k_close.textContent = fmt(close.at(-1));

  drawChart(json.history, [], 0);
}

/* ================= RUN PREDICT ================= */

runBtn.addEventListener('click', async () => {
  const ticker = (searchInput.value || selectedTicker || '').toUpperCase();
  if (!ticker) return alert('Select a ticker');

  const days = Number(horizonSelect.value); // 7 / 14 / 30
  modelStatus.textContent = 'running…';

  const hRes = await fetch(`/api/history/${ticker}?period=2y&interval=1d`);
  const hJson = await hRes.json();
  if (!hJson.history?.length) return;

  const pRes = await fetch(`/api/predict_horizon/${ticker}?days=${days}`);
  const pJson = await pRes.json();
  if (!pRes.ok) {
    modelStatus.textContent = 'error';
    return alert('Prediction failed');
  }

  const preds = pJson.predictions || [];
  const lastClose = pJson.last_close;

  k_close.textContent = fmt(lastClose);
  k_pred.textContent = preds.length ? fmt(preds.at(-1).predicted_close) : '—';

  if (preds.length) {
    const dir =
      preds.at(-1).predicted_close > lastClose
        ? 'UP'
        : preds.at(-1).predicted_close < lastClose
        ? 'DOWN'
        : 'FLAT';
    k_dir.textContent = dir;
  }

  modelStatus.textContent = 'done';
  drawChart(hJson.history, preds, days);
});

/* ================= CHART ================= */

function drawChart(history, preds, horizon) {
  const ctx = $('predictChart').getContext('2d');
  if (predictChart) predictChart.destroy();

  // 🔥 dynamic zoom: larger horizon → more history
  const HIST_WINDOW = horizon <= 7 ? 90 : horizon <= 14 ? 140 : 220;
  const histSlice = history.slice(-HIST_WINDOW);

  const labels = [
    ...histSlice.map(r => r.date),
    ...preds.map(p => p.date)
  ];

  const histData = [
    ...histSlice.map(r => r.Close),
    ...Array(preds.length).fill(null)
  ];

  const predData = [
    ...Array(histSlice.length - 1).fill(null),
    histSlice.at(-1).Close,
    ...preds.map(p => p.predicted_close)
  ];

  const allPrices = [
    ...histSlice.map(r => r.Close),
    ...preds.map(p => p.predicted_close)
  ];
  const minY = Math.min(...allPrices) * 0.97;
  const maxY = Math.max(...allPrices) * 1.03;

  predictChart = new Chart(ctx, {
    type: 'line',
    data: {
      labels,
      datasets: [
        {
          label: 'Historical',
          data: histData,
          borderColor: '#60a5fa',
          borderWidth: 2,
          pointRadius: 0,
          tension: 0.2
        },
        {
          label: `Predicted (${horizon} days)`,
          data: predData,
          borderColor: '#facc15',
          borderDash: [6, 4],
          borderWidth: 2,
          pointRadius: 4,
          tension: 0.25
        }
      ]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: 'index', intersect: false },
      plugins: {
        legend: { labels: { color: '#fff' } }
      },
      scales: {
        x: {
          ticks: { color: '#fff', maxTicksLimit: 8 },
          grid: { color: 'rgba(255,255,255,0.05)' }
        },
        y: {
          min: minY,
          max: maxY,
          ticks: {
            color: '#fff',
            callback: v => v.toLocaleString()
          },
          grid: { color: 'rgba(255,255,255,0.08)' }
        }
      }
    }
  });
}
