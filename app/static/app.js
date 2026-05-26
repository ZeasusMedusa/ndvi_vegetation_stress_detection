const form = document.querySelector("#analyze-form");
const fileInput = document.querySelector("#ndvi-file");
const fileName = document.querySelector("#file-name");
const analyzeButton = document.querySelector("#analyze-button");
const loading = document.querySelector("#loading");
const errorPanel = document.querySelector("#error-panel");
const errorMessage = document.querySelector("#error-message");
const results = document.querySelector("#results");
const assessmentText = document.querySelector("#assessment-text");
const explanationSummary = document.querySelector("#explanation-summary");
const explanationFormula = document.querySelector("#explanation-formula");
const explanationReason = document.querySelector("#explanation-reason");
const ndviPreview = document.querySelector("#ndvi-preview");
const stressMap = document.querySelector("#stress-map");
const stressClusters = document.querySelector("#stress-clusters");
const statsTable = document.querySelector("#stats-table");
const classesTable = document.querySelector("#classes-table");
const clustersTable = document.querySelector("#clusters-table");
const clustersEmpty = document.querySelector("#clusters-empty");
const clustersTableWrap = document.querySelector("#clusters-table-wrap");
const modal = document.querySelector("#image-modal");
const modalTitle = document.querySelector("#image-modal-title");
const modalStage = document.querySelector("#image-modal-stage");
const modalPreview = document.querySelector("#image-modal-preview");
const modalCloseButton = document.querySelector("#image-modal-close");
const modalResetButton = document.querySelector("#image-modal-reset");
const modalTriggers = Array.from(document.querySelectorAll("[data-modal-trigger]"));

const IMAGE_LABELS = {
  ndviPreview: "NDVI preview",
  stressMap: "Stress class map",
  stressClusters: "Stress clusters",
};

const EXPLANATION_FALLBACKS = {
  summary: "Пояснение расчёта пока не передано API.",
  formula: "Формула расчёта не передана API.",
  reason: "Причина итоговой оценки пока не передана API.",
};

const SEVERITY_LABELS = {
  high: "Высокая",
  medium: "Средняя",
  mixed: "Смешанная",
};

const MIN_MODAL_SCALE = 1;
const MAX_MODAL_SCALE = 4;
const MODAL_ZOOM_STEP = 0.2;

let modalScale = MIN_MODAL_SCALE;
let modalOffsetX = 0;
let modalOffsetY = 0;
let modalDragState = null;

const statsRows = [
  ["median_ndvi", "Медиана NDVI", formatNdvi],
  ["p25_ndvi", "25-й перцентиль NDVI", formatNdvi],
  ["p10_ndvi", "10-й перцентиль NDVI", formatNdvi],
  ["vegetation_coverage", "Покрытие растительностью", formatPercent],
  ["vegetation_core_coverage", "Покрытие ядра растительности", formatPercent],
  ["removed_edge_pixels_percent", "Удалённые краевые пиксели", formatPercent],
];

const classRows = [
  ["background", "Фон / NDVI ≤ 0.2"],
  ["normal", "Норма"],
  ["low_stress", "Низкий стресс"],
  ["medium_stress", "Средний стресс"],
  ["high_stress", "Высокий стресс"],
];

fileInput.addEventListener("change", () => {
  const file = getSelectedFile();
  fileName.textContent = file ? file.name : "Выберите .tif или .tiff";
  clearError();
  clearResults();
  updateButtonState(false);
});

modalTriggers.forEach((trigger) => {
  trigger.addEventListener("click", () => {
    const image = trigger.querySelector("img");
    if (!(image instanceof HTMLImageElement) || !image.currentSrc) {
      return;
    }

    openModal(image.currentSrc, getImageLabel(image));
  });
});

modalCloseButton.addEventListener("click", closeModal);
modalResetButton.addEventListener("click", resetModalZoom);

modal.addEventListener("click", (event) => {
  if (event.target === modal) {
    closeModal();
  }
});

document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && !modal.hidden) {
    closeModal();
  }
});

modalStage.addEventListener(
  "wheel",
  (event) => {
    if (modal.hidden) {
      return;
    }

    event.preventDefault();
    const direction = event.deltaY < 0 ? 1 : -1;
    setModalZoom(modalScale + direction * MODAL_ZOOM_STEP, event);
  },
  { passive: false },
);

modalStage.addEventListener("pointerdown", (event) => {
  if (modal.hidden || modalScale <= MIN_MODAL_SCALE) {
    return;
  }

  event.preventDefault();
  modalDragState = {
    pointerId: event.pointerId,
    startX: event.clientX,
    startY: event.clientY,
    offsetX: modalOffsetX,
    offsetY: modalOffsetY,
  };
  modalStage.setPointerCapture(event.pointerId);
  modalStage.classList.add("modal__stage--dragging");
});

modalStage.addEventListener("pointermove", (event) => {
  if (!modalDragState || modalDragState.pointerId !== event.pointerId) {
    return;
  }

  event.preventDefault();
  modalOffsetX = modalDragState.offsetX + event.clientX - modalDragState.startX;
  modalOffsetY = modalDragState.offsetY + event.clientY - modalDragState.startY;
  updateModalTransform();
});

modalStage.addEventListener("pointerup", endModalDrag);
modalStage.addEventListener("pointercancel", endModalDrag);

form.addEventListener("submit", async (event) => {
  event.preventDefault();

  const file = getSelectedFile();
  if (!file) {
    clearResults();
    showError("Выберите NDVI GeoTIFF файл перед запуском анализа.");
    return;
  }

  if (!isSupportedFile(file)) {
    clearResults();
    showError("Поддерживаются только файлы с расширением .tif или .tiff.");
    return;
  }

  clearError();
  clearResults();
  setLoading(true);

  try {
    const formData = new FormData();
    formData.append("ndvi", file);

    const response = await fetch("/api/analyze", {
      method: "POST",
      body: formData,
    });

    if (!response.ok) {
      throw new Error(await getErrorDetail(response));
    }

    const data = await response.json();
    renderResult(data);
  } catch (error) {
    showError(error.message || "Произошла ошибка при отправке файла на анализ.");
  } finally {
    setLoading(false);
  }
});

function getSelectedFile() {
  return fileInput.files && fileInput.files.length > 0 ? fileInput.files[0] : null;
}

function isSupportedFile(file) {
  return /\.(tif|tiff)$/i.test(file.name);
}

function updateButtonState(isLoading) {
  analyzeButton.disabled = isLoading || !getSelectedFile();
}

function setLoading(isLoading) {
  loading.hidden = !isLoading;
  analyzeButton.textContent = isLoading ? "Анализируется..." : "Анализировать";
  updateButtonState(isLoading);
}

function showError(message) {
  errorMessage.textContent = message;
  errorPanel.hidden = false;
}

function clearError() {
  errorMessage.textContent = "";
  errorPanel.hidden = true;
}

function clearResults() {
  results.hidden = true;
  assessmentText.textContent = "";
  explanationSummary.textContent = "";
  explanationFormula.textContent = "";
  explanationReason.textContent = "";
  clearImageCard(ndviPreview);
  clearImageCard(stressMap);
  clearImageCard(stressClusters);
  statsTable.replaceChildren();
  classesTable.replaceChildren();
  clustersTable.replaceChildren();
  clustersEmpty.hidden = true;
  clustersTableWrap.hidden = true;
  closeModal();
}

async function getErrorDetail(response) {
  try {
    const payload = await response.json();
    if (typeof payload.detail === "string" && payload.detail.trim()) {
      return payload.detail;
    }
  } catch (error) {
    return `Сервер вернул ошибку ${response.status}. Попробуйте другой GeoTIFF файл.`;
  }

  return `Сервер вернул ошибку ${response.status}. Проверьте файл и повторите анализ.`;
}

function renderResult(data) {
  const images = data.images || {};
  const explanation = data.explanation || {};

  assessmentText.textContent = data.assessment || "Оценка не получена от API.";
  explanationSummary.textContent = getTextValue(explanation.summary, EXPLANATION_FALLBACKS.summary);
  explanationFormula.textContent = getTextValue(explanation.formula, EXPLANATION_FALLBACKS.formula);
  explanationReason.textContent = getTextValue(explanation.reason, EXPLANATION_FALLBACKS.reason);

  setImageCardSource(ndviPreview, images.ndvi_preview);
  setImageCardSource(stressMap, images.stress_map);
  setImageCardSource(stressClusters, images.stress_clusters);

  renderRows(statsTable, statsRows, data.stats || {});
  renderRows(classesTable, classRows, data.class_percentages || {}, formatPercent);
  renderClusters(data.clusters);

  results.hidden = false;
}

function renderClusters(clusters) {
  const items = Array.isArray(clusters) ? clusters : [];

  if (items.length === 0) {
    clustersTable.replaceChildren();
    clustersTableWrap.hidden = true;
    clustersEmpty.hidden = false;
    return;
  }

  const fragment = document.createDocumentFragment();

  items.forEach((cluster) => {
    const row = document.createElement("tr");

    appendCell(row, "th", formatInteger(cluster.id), "row");
    appendCell(row, "td", formatSeverity(cluster.severity));
    appendCell(row, "td", formatInteger(cluster.area_pixels));
    appendCell(row, "td", formatNdvi(cluster.mean_ndvi));
    appendCell(row, "td", formatNdvi(cluster.median_ndvi));
    appendCell(row, "td", formatPercent(cluster.high_stress_percent));
    appendCell(row, "td", formatPercent(cluster.medium_stress_percent));

    fragment.append(row);
  });

  clustersTable.replaceChildren(fragment);
  clustersEmpty.hidden = true;
  clustersTableWrap.hidden = false;
}

function renderRows(tableBody, rows, values, fallbackFormatter) {
  const fragment = document.createDocumentFragment();

  rows.forEach(([key, label, formatter]) => {
    const row = document.createElement("tr");
    const heading = document.createElement("th");
    const value = document.createElement("td");

    heading.scope = "row";
    heading.textContent = label;
    value.textContent = (formatter || fallbackFormatter)(values[key]);

    row.append(heading, value);
    fragment.append(row);
  });

  tableBody.replaceChildren(fragment);
}

function appendCell(row, tagName, value, scope) {
  const cell = document.createElement(tagName);

  if (scope) {
    cell.scope = scope;
  }

  cell.textContent = value;
  row.append(cell);
}

function setImageCardSource(imageElement, base64Payload) {
  const button = imageElement.closest("[data-modal-trigger]");
  const payload = typeof base64Payload === "string" ? base64Payload.trim() : "";

  if (payload) {
    imageElement.src = `data:image/png;base64,${payload}`;
    if (button instanceof HTMLButtonElement) {
      button.disabled = false;
    }
    return;
  }

  clearImageCard(imageElement);
}

function clearImageCard(imageElement) {
  const button = imageElement.closest("[data-modal-trigger]");

  imageElement.removeAttribute("src");
  if (button instanceof HTMLButtonElement) {
    button.disabled = true;
  }
}

function getImageLabel(imageElement) {
  if (imageElement === ndviPreview) {
    return IMAGE_LABELS.ndviPreview;
  }

  if (imageElement === stressMap) {
    return IMAGE_LABELS.stressMap;
  }

  if (imageElement === stressClusters) {
    return IMAGE_LABELS.stressClusters;
  }

  return "Результат анализа";
}

function openModal(imageSource, title) {
  modalTitle.textContent = title;
  modalPreview.src = imageSource;
  modalPreview.alt = title;
  modal.hidden = false;
  modal.setAttribute("aria-hidden", "false");
  document.body.classList.add("modal-open");
  resetModalZoom();
}

function closeModal() {
  modal.hidden = true;
  modal.setAttribute("aria-hidden", "true");
  modalTitle.textContent = "";
  modalPreview.removeAttribute("src");
  modalPreview.alt = "";
  document.body.classList.remove("modal-open");
  resetModalZoom();
}

function resetModalZoom() {
  modalOffsetX = 0;
  modalOffsetY = 0;
  setModalZoom(MIN_MODAL_SCALE);
}

function setModalZoom(nextScale, event) {
  const previousScale = modalScale;
  modalScale = clamp(nextScale, MIN_MODAL_SCALE, MAX_MODAL_SCALE);

  if (event && previousScale !== modalScale) {
    const rect = modalStage.getBoundingClientRect();
    const cursorX = event.clientX - rect.left - rect.width / 2;
    const cursorY = event.clientY - rect.top - rect.height / 2;
    const scaleRatio = modalScale / previousScale;

    modalOffsetX = cursorX - (cursorX - modalOffsetX) * scaleRatio;
    modalOffsetY = cursorY - (cursorY - modalOffsetY) * scaleRatio;
  }

  if (modalScale === MIN_MODAL_SCALE) {
    modalOffsetX = 0;
    modalOffsetY = 0;
  }

  updateModalTransform();
}

function updateModalTransform() {
  modalPreview.style.transform = `translate(${modalOffsetX}px, ${modalOffsetY}px) scale(${modalScale})`;
  modalStage.classList.toggle("modal__stage--pannable", modalScale > MIN_MODAL_SCALE);
}

function endModalDrag(event) {
  if (!modalDragState || modalDragState.pointerId !== event.pointerId) {
    return;
  }

  if (modalStage.hasPointerCapture(event.pointerId)) {
    modalStage.releasePointerCapture(event.pointerId);
  }

  modalDragState = null;
  modalStage.classList.remove("modal__stage--dragging");
}

function clamp(value, min, max) {
  return Math.min(Math.max(value, min), max);
}

function getTextValue(value, fallback) {
  return typeof value === "string" && value.trim() ? value : fallback;
}

function formatNdvi(value) {
  const number = Number(value);
  return Number.isFinite(number) ? number.toFixed(3) : "—";
}

function formatPercent(value) {
  const number = Number(value);
  return Number.isFinite(number) ? `${number.toFixed(1)}%` : "—";
}

function formatInteger(value) {
  const number = Number(value);
  return Number.isFinite(number) ? number.toFixed(0) : "—";
}

function formatSeverity(value) {
  const key = typeof value === "string" ? value.trim().toLowerCase() : "";
  return SEVERITY_LABELS[key] || "—";
}
