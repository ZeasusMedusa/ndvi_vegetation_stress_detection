const form = document.querySelector("#analyze-form");
const fileInput = document.querySelector("#ndvi-file");
const fileName = document.querySelector("#file-name");
const analyzeButton = document.querySelector("#analyze-button");
const loading = document.querySelector("#loading");
const errorPanel = document.querySelector("#error-panel");
const errorMessage = document.querySelector("#error-message");
const results = document.querySelector("#results");
const assessmentText = document.querySelector("#assessment-text");
const ndviPreview = document.querySelector("#ndvi-preview");
const stressMap = document.querySelector("#stress-map");
const statsTable = document.querySelector("#stats-table");
const classesTable = document.querySelector("#classes-table");

const statsRows = [
  ["median_ndvi", "Медиана NDVI", formatNdvi],
  ["p25_ndvi", "25-й перцентиль NDVI", formatNdvi],
  ["p10_ndvi", "10-й перцентиль NDVI", formatNdvi],
  ["vegetation_coverage", "Покрытие растительностью", formatCoverage],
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
  ndviPreview.removeAttribute("src");
  stressMap.removeAttribute("src");
  statsTable.replaceChildren();
  classesTable.replaceChildren();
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

  assessmentText.textContent = data.assessment || "Оценка не получена от API.";
  ndviPreview.src = `data:image/png;base64,${images.ndvi_preview || ""}`;
  stressMap.src = `data:image/png;base64,${images.stress_map || ""}`;

  renderRows(statsTable, statsRows, data.stats || {});
  renderRows(classesTable, classRows, data.class_percentages || {}, formatPercent);

  results.hidden = false;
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

function formatNdvi(value) {
  const number = Number(value);
  return Number.isFinite(number) ? number.toFixed(3) : "—";
}

function formatCoverage(value) {
  const number = Number(value);
  return Number.isFinite(number) ? `${(number * 100).toFixed(1)}%` : "—";
}

function formatPercent(value) {
  const number = Number(value);
  return Number.isFinite(number) ? `${number.toFixed(1)}%` : "—";
}
