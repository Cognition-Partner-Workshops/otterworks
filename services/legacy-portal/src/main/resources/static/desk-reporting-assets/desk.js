const form = document.querySelector("#criteria");
const selector = form.elements.report;
const filters = document.querySelector("#filters");
const notice = document.querySelector("#notice");
const preview = document.querySelector("#preview");
const archive = document.querySelector("#archive");
const archiveEmpty = document.querySelector("#archive-empty");
const download = document.querySelector("#download");
const definitions = new Map();
const api = "/api/desk-reports";
const money = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });
const counts = new Intl.NumberFormat("en-US");
let previewRequest;
let archiveRequest;

function reportPath(code) {
  return `${api}/${encodeURIComponent(code)}`;
}

function setNotice(message, error = false) {
  notice.textContent = message;
  notice.dataset.error = String(error);
}

async function request(path, signal) {
  const response = await fetch(path, { signal, headers: { Accept: "application/json" } });
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(error.error || `Report request failed (${response.status})`);
  }
  return response.json();
}

function parameters() {
  const data = new FormData(form);
  const params = new URLSearchParams();
  for (const [key, value] of data.entries()) {
    if (key !== "report" && value !== "") {
      params.set(key, value);
    }
  }
  return params;
}

function textRow(tag, columns) {
  const row = document.createElement("tr");
  for (const value of columns) {
    const cell = document.createElement(tag);
    if (value instanceof Node) {
      cell.append(value);
    } else {
      cell.textContent = value;
    }
    row.append(cell);
  }
  return row;
}

function formatCell(column, value) {
  if (value === null || value === undefined) return "—";
  switch (column.type) {
    case "COUNT": return counts.format(value);
    case "MONEY": return money.format(value / 100);
    default: return String(value);
  }
}

function renderPreview(data) {
  const columns = data.report.columns;
  preview.tHead.replaceChildren(textRow("th", columns.map(column => column.label)));
  preview.tBodies[0].replaceChildren(...data.rows.map(row =>
    textRow("td", columns.map(column => formatCell(column, row[column.key])))));
  preview.hidden = data.rows.length === 0;
  setNotice(data.more ? `Showing the first ${data.rows.length} rows. Narrow the dates or export CSV.`
    : `${data.rows.length} rows match the selected criteria.`);
}

async function loadArchive(report) {
  archiveRequest?.abort();
  const controller = new AbortController();
  archiveRequest = controller;
  archive.hidden = true;
  archiveEmpty.textContent = "Loading exports…";
  try {
    const items = await request(`${reportPath(report.code)}/exports`, controller.signal);
    if (controller.signal.aborted) return;
    archive.tBodies[0].replaceChildren(...items.map(item => {
      const link = document.createElement("a");
      link.href = `${reportPath(report.code)}/exports/${encodeURIComponent(item.id)}.csv`;
      link.textContent = "Download";
      return textRow("td", [item.from, item.until, item.generatedAt.replace("T", " "),
        counts.format(item.rowCount), link]);
    }));
    archive.hidden = items.length === 0;
    archiveEmpty.textContent = items.length ? "" : "No saved exports for this report.";
  } catch (error) {
    if (!controller.signal.aborted) archiveEmpty.textContent = error.message;
  }
}

function selectReport() {
  previewRequest?.abort();
  preview.hidden = true;
  download.disabled = true;
  setNotice("");
  const report = definitions.get(selector.value);
  if (!report) return;
  document.querySelector("#description").textContent = report.description;
  filters.replaceChildren(...report.filters.map(key => {
    const label = document.createElement("label");
    label.append(key.charAt(0).toUpperCase() + key.slice(1));
    const input = document.createElement("input");
    input.name = key;
    input.maxLength = 48;
    label.append(input);
    return label;
  }));
  loadArchive(report);
}

async function start() {
  const end = new Date();
  const startDate = new Date(end);
  startDate.setUTCDate(end.getUTCDate() - 7);
  form.elements.from.value = startDate.toISOString().slice(0, 10);
  form.elements.until.value = end.toISOString().slice(0, 10);
  try {
    const catalog = await request(api);
    selector.replaceChildren(...catalog.map(report => {
      definitions.set(report.code, report);
      return new Option(report.title, report.code);
    }));
    selectReport();
  } catch (error) {
    setNotice(error.message, true);
  }
}

selector.addEventListener("change", selectReport);
form.addEventListener("input", () => {
  previewRequest?.abort();
  download.disabled = true;
});
form.addEventListener("submit", async event => {
  event.preventDefault();
  previewRequest?.abort();
  preview.hidden = true;
  download.disabled = true;
  const controller = new AbortController();
  previewRequest = controller;
  const report = selector.value;
  const params = parameters();
  setNotice("Loading preview…");
  try {
    const data = await request(`${reportPath(report)}/rows?${params}`, controller.signal);
    if (controller.signal.aborted) return;
    renderPreview(data);
    download.disabled = false;
  } catch (error) {
    if (!controller.signal.aborted) setNotice(error.message, true);
  }
});
download.addEventListener("click", () => {
  window.location.assign(`${reportPath(selector.value)}/download.csv?${parameters()}`);
});

start();
