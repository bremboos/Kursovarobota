/**
 * Клієнтська логіка веб-застосунку «Спотворення зображень при афінних перетвореннях».
 * Працює з FastAPI REST API (/api/images, /api/experiments, /api/analytics) та Chart.js.
 */

const METRIC_ROWS = [
  { key: "m00", label: "m₀₀ (Нульовий момент / маса)", fmt: (v) => v.toFixed(2), invariant: false },
  { key: "xc", label: "x_c (Центроїд X, пікс.)", fmt: (v) => v.toFixed(3), invariant: false },
  { key: "yc", label: "y_c (Центроїд Y, пікс.)", fmt: (v) => v.toFixed(3), invariant: false },
  { key: "theta", label: "θ (Кут головної осі інерції, °)", fmt: (v) => `${v >= 0 ? "+" : ""}${v.toFixed(3)}°`, invariant: false },
  { key: "mu20", label: "μ₂₀ (Центральний момент 2-го пор.)", fmt: (v) => v.toExponential(4), invariant: false },
  { key: "mu02", label: "μ₀₂ (Центральний момент 2-го пор.)", fmt: (v) => v.toExponential(4), invariant: false },
  { key: "mu11", label: "μ₁₁ (Мішаний момент 2-го пор.)", fmt: (v) => `${v >= 0 ? "+" : ""}${v.toExponential(4)}`, invariant: false },
  { key: "mu30", label: "μ₃₀ (Центральний момент 3-го пор.)", fmt: (v) => `${v >= 0 ? "+" : ""}${v.toExponential(4)}`, invariant: false },
  { key: "mu03", label: "μ₀₃ (Центральний момент 3-го пор.)", fmt: (v) => `${v >= 0 ? "+" : ""}${v.toExponential(4)}`, invariant: false },
  { key: "hu1", label: "Hu₁ (Інваріант подібності Ху 1)", fmt: (v) => v.toExponential(6), invariant: true },
  { key: "hu2", label: "Hu₂ (Інваріант подібності Ху 2)", fmt: (v) => v.toExponential(6), invariant: true },
  { key: "hu3", label: "Hu₃ (Інваріант подібності Ху 3)", fmt: (v) => v.toExponential(6), invariant: true },
  { key: "flusser_i1", label: "Flusser I₁ (Афінний інваріант 1)", fmt: (v) => v.toExponential(6), invariant: true },
  { key: "flusser_i2", label: "Flusser I₂ (Афінний інваріант 2)", fmt: (v) => `${v >= 0 ? "+" : ""}${v.toExponential(6)}`, invariant: true },
];

const state = {
  images: [],
  currentImageId: null,
  previewAbort: null,
  previewTimer: null,
  charts: {
    shear: null,
    rotation: null,
    summary: null,
  },
};

function showToast(message, isError = false) {
  const container = document.getElementById("toastContainer");
  const el = document.createElement("div");
  el.className = "toast";
  if (isError) {
    el.style.borderColor = "#c94a53";
    el.style.background = "#3b171b";
  }
  el.textContent = message;
  container.appendChild(el);
  setTimeout(() => el.remove(), 3800);
}

function errorBadgeHtml(pct) {
  let cls = "err-green";
  if (pct >= 2.0 && pct <= 10.0) cls = "err-yellow";
  else if (pct > 10.0) cls = "err-red";
  const text = pct < 1000 ? `${pct.toFixed(3)}%` : `${pct.toExponential(2)}%`;
  return `<span class="badge ${cls}">${text}</span>`;
}

function formatMatrix3x3(m) {
  const fmt = (v, w = 7, p = 4) => {
    const s = `${v >= 0 ? "+" : ""}${v.toFixed(p)}`;
    return s.padStart(w, " ");
  };
  return [
    `⎡ ${fmt(m[0][0])}  ${fmt(m[0][1])}  ${fmt(m[0][2], 8, 2)} ⎤`,
    `⎢ ${fmt(m[1][0])}  ${fmt(m[1][1])}  ${fmt(m[1][2], 8, 2)} ⎥`,
    `⎣ ${fmt(m[2][0])}  ${fmt(m[2][1])}  ${fmt(m[2][2], 8, 2)} ⎦`,
  ].join("\n");
}

async function apiFetch(url, options = {}) {
  const resp = await fetch(url, options);
  if (resp.status === 204) return null;
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    throw new Error(data.detail || `HTTP помилка ${resp.status}`);
  }
  return data;
}

// ==================== ІНІЦІАЛІЗАЦІЯ ТА СТАТУС ====================

async function refreshHealth() {
  try {
    const h = await apiFetch("/api/health");
    const badge = document.getElementById("healthBadge");
    badge.textContent = `БД ${h.dialect.toUpperCase()}: OK | Фото: ${h.images_count} | Експ.: ${h.experiments_count}`;
    document.getElementById("journalCountBadge").textContent = h.experiments_count;
  } catch (err) {
    const badge = document.getElementById("healthBadge");
    badge.textContent = "Помилка з'єднання з сервером";
    badge.style.background = "#4b1b20";
    badge.style.color = "#ff8a80";
  }
}

async function loadImagesCatalog(selectIdToKeep = null) {
  state.images = await apiFetch("/api/images");
  const labSelect = document.getElementById("imageSelect");
  const filterSelect = document.getElementById("filterImageSelect");
  const analyticsSelect = document.getElementById("analyticsImageSelect");

  labSelect.innerHTML = "";
  analyticsSelect.innerHTML = "";
  filterSelect.innerHTML = `<option value="">Усі зображення</option>`;

  for (const img of state.images) {
    const tag = img.source_type === "preset" ? "[Пресет]" : "[Завантажено]";
    const optText = `${tag} ${img.name}`;
    labSelect.add(new Option(optText, img.id));
    analyticsSelect.add(new Option(optText, img.id));
    filterSelect.add(new Option(optText, img.id));
  }

  if (selectIdToKeep && state.images.some((i) => i.id === selectIdToKeep)) {
    state.currentImageId = selectIdToKeep;
  } else if (state.images.length > 0) {
    state.currentImageId = state.images[0].id;
  }

  if (state.currentImageId) {
    labSelect.value = String(state.currentImageId);
    analyticsSelect.value = String(state.currentImageId);
  }
  syncCurrentOriginalView();
}

function getCurrentImageObj() {
  return state.images.find((i) => i.id === Number(state.currentImageId)) || null;
}

function syncCurrentOriginalView() {
  const imgObj = getCurrentImageObj();
  const delBtn = document.getElementById("deleteImageBtn");
  if (!imgObj) return;

  delBtn.hidden = imgObj.source_type !== "uploaded";
  document.getElementById("origPreviewImg").src = `${imgObj.overlay_url}?t=${Date.now()}`;
  const bm = imgObj.baseline_moments;
  document.getElementById("origCaption").textContent =
    `Центроїд: (${bm.xc.toFixed(1)}, ${bm.yc.toFixed(1)}) | Вісь θ: ${bm.theta >= 0 ? "+" : ""}${bm.theta.toFixed(2)}°`;
}

// ==================== ПОВЗУНКИ ТА ПРЕВ'Ю ====================

function getSliderParams() {
  return {
    image_id: Number(state.currentImageId),
    interpolation_code: document.getElementById("interpSelect").value,
    angle_deg: parseFloat(document.getElementById("sl_angle").value),
    scale_x: parseFloat(document.getElementById("sl_sx").value),
    scale_y: parseFloat(document.getElementById("sl_sy").value),
    shear_x: parseFloat(document.getElementById("sl_shear_x").value),
    shear_y: parseFloat(document.getElementById("sl_shear_y").value),
    shift_x: parseFloat(document.getElementById("sl_tx").value),
    shift_y: parseFloat(document.getElementById("sl_ty").value),
  };
}

function updateSliderLabels() {
  const p = getSliderParams();
  document.getElementById("val_angle").textContent = `${p.angle_deg >= 0 ? "+" : ""}${p.angle_deg.toFixed(1)}°`;
  document.getElementById("val_sx").textContent = p.scale_x.toFixed(2);
  document.getElementById("val_sy").textContent = p.scale_y.toFixed(2);
  document.getElementById("val_shear_x").textContent = `${p.shear_x >= 0 ? "+" : ""}${p.shear_x.toFixed(2)}`;
  document.getElementById("val_shear_y").textContent = `${p.shear_y >= 0 ? "+" : ""}${p.shear_y.toFixed(2)}`;
  document.getElementById("val_tx").textContent = `${p.shift_x >= 0 ? "+" : ""}${p.shift_x.toFixed(0)} px`;
  document.getElementById("val_ty").textContent = `${p.shift_y >= 0 ? "+" : ""}${p.shift_y.toFixed(0)} px`;
}

function setSliders({
  angle_deg = 0,
  scale_x = 1.0,
  scale_y = 1.0,
  shear_x = 0.0,
  shear_y = 0.0,
  shift_x = 0,
  shift_y = 0,
  interpolation_code = null,
  suggestedTitle = null,
}) {
  document.getElementById("sl_angle").value = angle_deg;
  document.getElementById("sl_sx").value = scale_x;
  document.getElementById("sl_sy").value = scale_y;
  document.getElementById("sl_shear_x").value = shear_x;
  document.getElementById("sl_shear_y").value = shear_y;
  document.getElementById("sl_tx").value = shift_x;
  document.getElementById("sl_ty").value = shift_y;
  if (interpolation_code) {
    document.getElementById("interpSelect").value = interpolation_code;
  }
  if (suggestedTitle) {
    document.getElementById("expTitleInput").value = suggestedTitle;
  }
  updateSliderLabels();
  schedulePreview(0);
}

function schedulePreview(delayMs = 35) {
  if (state.previewTimer) clearTimeout(state.previewTimer);
  state.previewTimer = setTimeout(runPreviewNow, delayMs);
}

async function runPreviewNow() {
  if (!state.currentImageId) return;
  if (state.previewAbort) state.previewAbort.abort();
  state.previewAbort = new AbortController();

  const t0 = performance.now();
  try {
    const data = await apiFetch("/api/experiments/preview", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(getSliderParams()),
      signal: state.previewAbort.signal,
    });

    document.getElementById("transPreviewImg").src = data.transformed_overlay_base64;
    const tm = data.transformed_moments;
    document.getElementById("transCaption").textContent =
      tm.m00 > 1e-6
        ? `Центроїд: (${tm.xc.toFixed(1)}, ${tm.yc.toFixed(1)}) | Вісь θ: ${tm.theta >= 0 ? "+" : ""}${tm.theta.toFixed(2)}°`
        : "Об'єкт за межами кадру (m₀₀ = 0)";

    document.getElementById("matrixPre").textContent = formatMatrix3x3(data.matrix_3x3);
    document.getElementById("jacobianInfo").textContent =
      `Якобіан det(A₂ₓ₂): ${data.jacobian_det.toFixed(4)} | Масштаб площі: ${Math.abs(data.jacobian_det).toFixed(4)}`;

    renderMomentsComparisonTable(data.original_moments, data.transformed_moments, data.relative_errors_pct);
    const dt = Math.round(performance.now() - t0);
    document.getElementById("previewLatency").textContent = `Розраховано за ${dt} мс`;
  } catch (err) {
    if (err.name === "AbortError") return;
    showToast(err.message, true);
  }
}

function renderMomentsComparisonTable(orig, trans, errors) {
  const tbody = document.getElementById("momentsTableBody");
  tbody.innerHTML = METRIC_ROWS.map((row) => {
    const vOrig = orig[row.key];
    const vTrans = trans[row.key];
    const errPct = errors[row.key] ?? 0;
    return `
      <tr class="${row.invariant ? "row-invariant" : ""}">
        <td>${row.label}</td>
        <td class="num-col">${row.fmt(vOrig)}</td>
        <td class="num-col">${row.fmt(vTrans)}</td>
        <td class="num-col">${errorBadgeHtml(errPct)}</td>
      </tr>
    `;
  }).join("");
}

// ==================== ЗБЕРЕЖЕННЯ ТА ЖУРНАЛ БД ====================

async function saveCurrentExperiment() {
  const params = getSliderParams();
  const title = document.getElementById("expTitleInput").value.trim() || "Афінний експеримент";
  const description = document.getElementById("expDescInput").value.trim() || null;

  try {
    const saved = await apiFetch("/api/experiments", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...params, title, description }),
    });
    showToast(`Експеримент #${saved.id} «${saved.title}» збережено у БД!`);
    await refreshHealth();
    await loadJournalTable();
  } catch (err) {
    showToast(err.message, true);
  }
}

async function loadJournalTable() {
  const imgFilter = document.getElementById("filterImageSelect").value;
  const interpFilter = document.getElementById("filterInterpSelect").value;
  const qs = new URLSearchParams({ limit: "100", offset: "0" });
  if (imgFilter) qs.set("image_id", imgFilter);
  if (interpFilter) qs.set("interpolation_code", interpFilter);

  try {
    const page = await apiFetch(`/api/experiments?${qs.toString()}`);
    const tbody = document.getElementById("journalTableBody");
    if (page.items.length === 0) {
      tbody.innerHTML = `<tr><td colspan="11" style="text-align:center;color:#98a3b8;padding:22px;">
        У журналі БД поки немає записів за обраним фільтром. Збережіть експеримент у вкладці «Лабораторія» або натисніть «+ Додати серію демо-експериментів».
      </td></tr>`;
      return;
    }

    tbody.innerHTML = page.items.map((exp) => {
      const m = exp.metrics;
      const paramsSummary = `θ=${exp.angle_deg.toFixed(1)}°, s=(${exp.scale_x.toFixed(2)}, ${exp.scale_y.toFixed(2)}), sh=(${exp.shear_x.toFixed(2)}, ${exp.shear_y.toFixed(2)})`;
      const dt = new Date(exp.created_at).toLocaleString("uk-UA");
      return `
        <tr>
          <td>#${exp.id}</td>
          <td>
            <strong>${escapeHtml(exp.title)}</strong>
            ${exp.description ? `<div style="font-size:11px;color:#98a3b8;">${escapeHtml(exp.description)}</div>` : ""}
          </td>
          <td>${escapeHtml(exp.image_name)}</td>
          <td><code>${exp.interpolation_code}</code></td>
          <td><code style="font-size:11.5px;">${paramsSummary}</code></td>
          <td class="num-col">${errorBadgeHtml(m.err_hu1)}</td>
          <td class="num-col">${errorBadgeHtml(m.err_hu2)}</td>
          <td class="num-col">${errorBadgeHtml(m.err_flusser_i1)}</td>
          <td class="num-col">${errorBadgeHtml(m.err_flusser_i2)}</td>
          <td style="font-size:11.5px;color:#98a3b8;">${dt}</td>
          <td>
            <div class="row-inline">
              <button class="btn btn-secondary btn-sm" onclick="viewExperimentModal(${exp.id})">Перегляд</button>
              <button class="btn btn-outline btn-sm" onclick="editExperimentPrompt(${exp.id}, '${escapeJs(exp.title)}', '${escapeJs(exp.description || "")}')">Редагувати</button>
              <button class="btn btn-danger btn-sm" onclick="deleteExperimentRow(${exp.id})">✕</button>
            </div>
          </td>
        </tr>
      `;
    }).join("");
  } catch (err) {
    showToast(err.message, true);
  }
}

function escapeHtml(str) {
  return String(str)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function escapeJs(str) {
  return String(str).replaceAll("\\", "\\\\").replaceAll("'", "\\'");
}

window.viewExperimentModal = async function (expId) {
  try {
    const exp = await apiFetch(`/api/experiments/${expId}`);
    const modal = document.getElementById("experimentModal");
    document.getElementById("modalTitle").textContent = `Експеримент #${exp.id}: ${exp.title}`;

    const rowsHtml = METRIC_ROWS.map((r) => `
      <tr class="${r.invariant ? "row-invariant" : ""}">
        <td>${r.label}</td>
        <td class="num-col">${r.fmt(exp.baseline_moments[r.key])}</td>
        <td class="num-col">${r.fmt(exp.metrics[r.key])}</td>
        <td class="num-col">${errorBadgeHtml(exp.relative_errors_pct[r.key] ?? 0)}</td>
      </tr>
    `).join("");

    document.getElementById("modalBody").innerHTML = `
      <div style="display:grid;grid-template-columns:240px 1fr;gap:14px;align-items:start;margin-bottom:12px;">
        <div class="image-frame" style="max-width:240px;">
          <img src="${exp.result_image_url}" alt="Результат #${exp.id}" />
        </div>
        <div>
          <p style="margin:0 0 6px;"><strong>Зображення:</strong> ${escapeHtml(exp.image_name)}</p>
          <p style="margin:0 0 6px;"><strong>Інтерполяція:</strong> ${escapeHtml(exp.interpolation_title_uk)}</p>
          <p style="margin:0 0 8px;"><strong>Параметри:</strong> θ=${exp.angle_deg}°, sx=${exp.scale_x}, sy=${exp.scale_y}, shear_x=${exp.shear_x}, shear_y=${exp.shear_y}, tx=${exp.shift_x}, ty=${exp.shift_y}</p>
          <pre class="matrix-box" style="text-align:left;">${formatMatrix3x3(exp.matrix_3x3)}</pre>
          <button class="btn btn-primary btn-sm" onclick="applyExperimentToLab(${exp.id})">
            Завантажити ці параметри в Лабораторію
          </button>
        </div>
      </div>
      <div class="table-responsive">
        <table class="data-table">
          <thead>
            <tr><th>Характеристика</th><th class="num-col">Оригінал</th><th class="num-col">Після перетворення</th><th class="num-col">Δ%</th></tr>
          </thead>
          <tbody>${rowsHtml}</tbody>
        </table>
      </div>
    `;
    modal.hidden = false;
  } catch (err) {
    showToast(err.message, true);
  }
};

window.applyExperimentToLab = async function (expId) {
  const exp = await apiFetch(`/api/experiments/${expId}`);
  document.getElementById("experimentModal").hidden = true;
  state.currentImageId = exp.image_id;
  document.getElementById("imageSelect").value = String(exp.image_id);
  syncCurrentOriginalView();
  setSliders({
    angle_deg: exp.angle_deg,
    scale_x: exp.scale_x,
    scale_y: exp.scale_y,
    shear_x: exp.shear_x,
    shear_y: exp.shear_y,
    shift_x: exp.shift_x,
    shift_y: exp.shift_y,
    interpolation_code: exp.interpolation_code,
    suggestedTitle: exp.title,
  });
  activateTab("tab-lab");
};

window.editExperimentPrompt = async function (expId, currentTitle, currentDesc) {
  const newTitle = window.prompt("Нова назва експерименту:", currentTitle);
  if (newTitle === null) return;
  const newDesc = window.prompt("Опис / примітка до експерименту:", currentDesc);
  if (newDesc === null) return;

  try {
    await apiFetch(`/api/experiments/${expId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title: newTitle, description: newDesc }),
    });
    showToast(`Запис #${expId} оновлено`);
    await loadJournalTable();
  } catch (err) {
    showToast(err.message, true);
  }
};

window.deleteExperimentRow = async function (expId) {
  if (!window.confirm(`Видалити експеримент #${expId} із бази даних?`)) return;
  try {
    await apiFetch(`/api/experiments/${expId}`, { method: "DELETE" });
    showToast(`Експеримент #${expId} видалено`);
    await refreshHealth();
    await loadJournalTable();
  } catch (err) {
    showToast(err.message, true);
  }
};

async function seedDemoExperimentsBatch() {
  if (!state.currentImageId) return;
  const imgId = Number(state.currentImageId);
  const presets = [
    { title: "Подібність (35°, 0.8x) — NEAREST", interpolation_code: "NEAREST", angle_deg: 35, scale_x: 0.8, scale_y: 0.8, shear_x: 0 },
    { title: "Подібність (35°, 0.8x) — LINEAR", interpolation_code: "LINEAR", angle_deg: 35, scale_x: 0.8, scale_y: 0.8, shear_x: 0 },
    { title: "Подібність (35°, 0.8x) — CUBIC", interpolation_code: "CUBIC", angle_deg: 35, scale_x: 0.8, scale_y: 0.8, shear_x: 0 },
    { title: "Подібність (35°, 0.8x) — LANCZOS4", interpolation_code: "LANCZOS4", angle_deg: 35, scale_x: 0.8, scale_y: 0.8, shear_x: 0 },
    { title: "Горизонтальний скіс (shear_x=0.30) — CUBIC", interpolation_code: "CUBIC", angle_deg: 0, scale_x: 1.0, scale_y: 1.0, shear_x: 0.30 },
    { title: "Загальне афінне спотворення — LANCZOS4", interpolation_code: "LANCZOS4", angle_deg: 24, scale_x: 0.9, scale_y: 0.78, shear_x: 0.25 },
  ];

  try {
    for (const item of presets) {
      await apiFetch("/api/experiments", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          image_id: imgId,
          ...item,
          shear_y: 0,
          shift_x: 0,
          shift_y: 0,
          description: "Автоматична демонстраційна серія для порівняння інтерполяцій та інваріантів",
        }),
      });
    }
    showToast("Додано 6 демонстраційних експериментів у БД!");
    await refreshHealth();
    await loadJournalTable();
  } catch (err) {
    showToast(err.message, true);
  }
}

// ==================== АНАЛІТИКА ТА ГРАФІКИ CHART.JS ====================

async function refreshAnalyticsAndCharts() {
  const imageId = Number(document.getElementById("analyticsImageSelect").value || state.currentImageId);
  if (!imageId) return;

  try {
    const [shearSweep, rotSweep, summary] = await Promise.all([
      apiFetch("/api/analytics/sweep", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          image_id: imageId,
          parameter: "shear_x",
          start: 0.0,
          stop: 0.5,
          steps: 11,
          interpolation_codes: ["CUBIC"],
        }),
      }),
      apiFetch("/api/analytics/sweep", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          image_id: imageId,
          parameter: "angle_deg",
          start: 0.0,
          stop: 90.0,
          steps: 19,
          interpolation_codes: ["NEAREST", "LINEAR", "CUBIC", "LANCZOS4"],
        }),
      }),
      apiFetch("/api/analytics/summary"),
    ]);

    renderShearChart(shearSweep);
    renderRotationInterpChart(rotSweep);
    renderDbSummary(summary);
  } catch (err) {
    showToast(err.message, true);
  }
}

function renderShearChart(sweep) {
  if (typeof Chart === "undefined") return;
  const cubic = sweep.series[0];
  if (!cubic) return;

  const ctx = document.getElementById("shearChartCanvas").getContext("2d");
  if (state.charts.shear) state.charts.shear.destroy();

  state.charts.shear = new Chart(ctx, {
    type: "line",
    data: {
      labels: sweep.x_values.map((v) => v.toFixed(2)),
      datasets: [
        { label: "Δ% Hu₁ (подібність)", data: cubic.err_hu1, borderColor: "#ffb74d", backgroundColor: "#ffb74d", tension: 0.25 },
        { label: "Δ% Hu₂ (подібність)", data: cubic.err_hu2, borderColor: "#ff5252", backgroundColor: "#ff5252", tension: 0.25 },
        { label: "Δ% Flusser I₁ (афінний)", data: cubic.err_flusser_i1, borderColor: "#69f0ae", backgroundColor: "#69f0ae", borderWidth: 2.5, tension: 0.25 },
        { label: "Δ% Flusser I₂ (афінний)", data: cubic.err_flusser_i2, borderColor: "#00e5ff", backgroundColor: "#00e5ff", borderWidth: 2.5, tension: 0.25 },
      ],
    },
    options: chartCommonOptions("Коефіцієнт скосу shear_x", "Відносна похибка Δ%"),
  });
}

function renderRotationInterpChart(sweep) {
  if (typeof Chart === "undefined") return;
  const palette = {
    NEAREST: "#ff5252",
    LINEAR: "#ffd54f",
    CUBIC: "#69f0ae",
    LANCZOS4: "#4c8bf5",
  };

  const ctx = document.getElementById("rotationInterpChartCanvas").getContext("2d");
  if (state.charts.rotation) state.charts.rotation.destroy();

  state.charts.rotation = new Chart(ctx, {
    type: "line",
    data: {
      labels: sweep.x_values.map((v) => `${v.toFixed(0)}°`),
      datasets: sweep.series.map((s) => ({
        label: s.interpolation_code,
        data: s.err_flusser_i1,
        borderColor: palette[s.interpolation_code] || "#fff",
        backgroundColor: palette[s.interpolation_code] || "#fff",
        tension: 0.2,
      })),
    },
    options: chartCommonOptions("Кут повороту θ (°)", "Похибка Δ% Flusser I₁"),
  });
}

function renderDbSummary(summary) {
  document.getElementById("summaryTotalsTag").textContent =
    `Зображень: ${summary.total_images} | Експериментів у БД: ${summary.total_experiments}`;

  const tbody = document.getElementById("analyticsSummaryBody");
  tbody.innerHTML = summary.by_interpolation.map((r) => `
    <tr>
      <td><strong>${r.interpolation_code}</strong> — <span style="color:#98a3b8;">${escapeHtml(r.interpolation_title_uk)}</span></td>
      <td class="num-col">${r.experiments_count}</td>
      <td class="num-col">${r.avg_err_m00.toFixed(3)}%</td>
      <td class="num-col">${r.max_err_m00.toFixed(3)}%</td>
      <td class="num-col">${r.avg_err_hu1.toFixed(3)}%</td>
      <td class="num-col">${r.avg_err_hu2.toFixed(3)}%</td>
      <td class="num-col">${errorBadgeHtml(r.avg_err_flusser_i1)}</td>
      <td class="num-col">${errorBadgeHtml(r.max_err_flusser_i1)}</td>
    </tr>
  `).join("");

  if (typeof Chart === "undefined") return;
  const ctx = document.getElementById("dbSummaryChartCanvas").getContext("2d");
  if (state.charts.summary) state.charts.summary.destroy();

  state.charts.summary = new Chart(ctx, {
    type: "bar",
    data: {
      labels: summary.by_interpolation.map((r) => r.interpolation_code),
      datasets: [
        {
          label: "Сер. Δ% m₀₀",
          data: summary.by_interpolation.map((r) => r.avg_err_m00),
          backgroundColor: "#4c8bf5",
        },
        {
          label: "Сер. Δ% Flusser I₁",
          data: summary.by_interpolation.map((r) => r.avg_err_flusser_i1),
          backgroundColor: "#69f0ae",
        },
      ],
    },
    options: chartCommonOptions("Метод інтерполяції (БД)", "Середня похибка Δ%"),
  });
}

function chartCommonOptions(xTitle, yTitle) {
  return {
    responsive: true,
    maintainAspectRatio: false,
    plugins: {
      legend: { labels: { color: "#dce4f2", font: { size: 11.5 } } },
    },
    scales: {
      x: {
        title: { display: true, text: xTitle, color: "#98a3b8" },
        ticks: { color: "#98a3b8" },
        grid: { color: "rgba(255,255,255,0.06)" },
      },
      y: {
        title: { display: true, text: yTitle, color: "#98a3b8" },
        ticks: { color: "#98a3b8" },
        grid: { color: "rgba(255,255,255,0.06)" },
      },
    },
  };
}

// ==================== НАВІГАЦІЯ ТА ПОДІЇ ====================

function activateTab(tabId) {
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.tab === tabId);
  });
  document.querySelectorAll(".tab-panel").forEach((panel) => {
    panel.classList.toggle("active", panel.id === tabId);
  });

  if (tabId === "tab-journal") {
    loadJournalTable();
  } else if (tabId === "tab-analytics") {
    refreshAnalyticsAndCharts();
  }
}

document.addEventListener("DOMContentLoaded", async () => {
  // Вкладки
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => activateTab(btn.dataset.tab));
  });

  // Зміна активного зображення
  document.getElementById("imageSelect").addEventListener("change", (e) => {
    state.currentImageId = Number(e.target.value);
    syncCurrentOriginalView();
    schedulePreview(0);
  });

  // Видалення завантаженого користувачем фото
  document.getElementById("deleteImageBtn").addEventListener("click", async () => {
    const imgObj = getCurrentImageObj();
    if (!imgObj || imgObj.source_type !== "uploaded") return;
    if (!window.confirm(`Видалити зображення «${imgObj.name}» та всі його експерименти з БД?`)) return;
    try {
      await apiFetch(`/api/images/${imgObj.id}`, { method: "DELETE" });
      showToast(`Зображення «${imgObj.name}» видалено`);
      await loadImagesCatalog();
      await refreshHealth();
      schedulePreview(0);
    } catch (err) {
      showToast(err.message, true);
    }
  });

  // Завантаження нового фото
  document.getElementById("uploadThreshold").addEventListener("input", (e) => {
    document.getElementById("uploadThresholdVal").textContent = e.target.value;
  });

  document.getElementById("uploadForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const fileInput = document.getElementById("uploadFile");
    if (!fileInput.files.length) return;

    const fd = new FormData();
    fd.append("file", fileInput.files[0]);
    const customName = document.getElementById("uploadName").value.trim();
    if (customName) fd.append("name", customName);
    fd.append("bg_threshold", document.getElementById("uploadThreshold").value);

    try {
      const created = await apiFetch("/api/images/upload", { method: "POST", body: fd });
      showToast(`Завантажено «${created.name}» (id=${created.id})`);
      e.target.reset();
      document.getElementById("uploadThresholdVal").textContent = "25";
      await loadImagesCatalog(created.id);
      await refreshHealth();
      schedulePreview(0);
    } catch (err) {
      showToast(err.message, true);
    }
  });

  // Повзунки та метод інтерполяції
  ["sl_angle", "sl_sx", "sl_sy", "sl_shear_x", "sl_shear_y", "sl_tx", "sl_ty"].forEach((id) => {
    document.getElementById(id).addEventListener("input", () => {
      updateSliderLabels();
      schedulePreview(35);
    });
  });
  document.getElementById("interpSelect").addEventListener("change", () => schedulePreview(0));

  // Кнопки швидких сценаріїв
  document.getElementById("btnPresetReset").addEventListener("click", () =>
    setSliders({ suggestedTitle: "Оригінал (тотожне перетворення)" })
  );
  document.getElementById("btnPresetSim").addEventListener("click", () =>
    setSliders({
      angle_deg: 35,
      scale_x: 0.8,
      scale_y: 0.8,
      suggestedTitle: "Тест подібності (Поворот 35° + Масштаб 0.8x)",
    })
  );
  document.getElementById("btnPresetShear").addEventListener("click", () =>
    setSliders({
      shear_x: 0.3,
      suggestedTitle: "Тест горизонтального скосу (shear_x = 0.30)",
    })
  );

  // Збереження в БД
  document.getElementById("btnSaveExperiment").addEventListener("click", saveCurrentExperiment);

  // Журнал БД
  document.getElementById("filterImageSelect").addEventListener("change", loadJournalTable);
  document.getElementById("filterInterpSelect").addEventListener("change", loadJournalTable);
  document.getElementById("btnRefreshJournal").addEventListener("click", loadJournalTable);
  document.getElementById("btnSeedDemoBatch").addEventListener("click", seedDemoExperimentsBatch);
  document.getElementById("btnExportCsv").addEventListener("click", () => {
    const imgFilter = document.getElementById("filterImageSelect").value;
    const interpFilter = document.getElementById("filterInterpSelect").value;
    const qs = new URLSearchParams();
    if (imgFilter) qs.set("image_id", imgFilter);
    if (interpFilter) qs.set("interpolation_code", interpFilter);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    window.location.href = `/api/experiments/export/csv${suffix}`;
  });

  // Аналітика
  document.getElementById("btnRunAnalytics").addEventListener("click", refreshAnalyticsAndCharts);
  document.getElementById("analyticsImageSelect").addEventListener("change", refreshAnalyticsAndCharts);

  // Модальне вікно
  document.getElementById("modalCloseBtn").addEventListener("click", () => {
    document.getElementById("experimentModal").hidden = true;
  });
  document.getElementById("experimentModal").addEventListener("click", (e) => {
    if (e.target.id === "experimentModal") e.target.hidden = true;
  });

  // Початкове завантаження даних
  await refreshHealth();
  await loadImagesCatalog();
  updateSliderLabels();
  await runPreviewNow();
});
