"use strict";

const get = (id) => document.getElementById(id);
const state = {csrf: "", dataset: null, datasets: new Map(), upload: null, busy: false};

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function describeError(error) {
  const node = get("notice");
  node.replaceChildren(element("p", error.message));
  const samples = error.details?.samples;
  if (samples?.length) {
    node.append(element("pre", samples.map((item) => (
      `Row ${item.row}, ${item.column}: ${item.value} — ${item.message}`
    )).join("\n")));
  }
  if (error.details?.execution?.trace?.length) {
    const details = element("details");
    details.append(
      element("summary", "Partial operation trace"),
      element("pre", JSON.stringify(error.details.execution.trace, null, 2)),
    );
    node.append(details);
  }
  node.hidden = false;
  node.focus();
}

function clearError() {
  get("notice").hidden = true;
}

function reportProgress(message) {
  get("progress").textContent = message;
  get("progress").hidden = !message;
}

function apiError(data) {
  return Object.assign(new Error(data?.message || "The server could not complete the request. Try again."), {
    details: data?.details, code: data?.code,
  });
}

function parseResponse(text) {
  // Read complete string or number tokens so digits inside quoted text are preserved.
  // Keep unsafe integer tokens as display strings before JSON.parse can round them.
  const tokens = /"(?:[^"\\]|\\[\s\S])*"|-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?/g;
  const precise = text.replace(tokens, (token) => {
    if (token.startsWith('"') || /[.eE]/.test(token) || Number.isSafeInteger(Number(token))) return token;
    return JSON.stringify(token);
  });
  try {
    return JSON.parse(precise);
  } catch {
    throw apiError();
  }
}

async function request(path, {method = "GET", body} = {}) {
  const headers = {};
  if (method !== "GET" && state.csrf) headers["X-CSRF-Token"] = state.csrf;
  if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(body);
  }
  const response = await fetch(path, {method, headers, body, credentials: "same-origin"});
  if (response.status === 204) return null;
  const data = parseResponse(await response.text());
  if (!response.ok) throw apiError(data);
  return data;
}

function controls() {
  const ready = Boolean(state.csrf) && !state.busy;
  get("example").disabled = !ready;
  get("upload-button").disabled = !ready;
  get("dataset-list").disabled = !ready;
  get("delete").disabled = !ready;
  get("save-schema").disabled = !ready;
  get("run").disabled = !ready || !state.dataset;
}

async function action(message, job) {
  if (state.busy) return;
  state.busy = true;
  clearError();
  controls();
  reportProgress(message);
  try {
    await job();
  } catch (error) {
    if (error.name !== "AbortError") describeError(error);
  } finally {
    state.busy = false;
    reportProgress("");
    controls();
  }
}

function shownValue(value) {
  if (value === null) return element("span", "Missing", "hint");
  const string = String(value);
  if (string.length <= 42 && !/[\r\n]/.test(string)) return element("span", string);
  const detail = element("details");
  detail.append(element("summary", string.slice(0, 42) + "…"), element("span", string));
  return detail;
}

function table(columns, rows, ariaLabel) {
  const wrap = element("div", undefined, "records");
  wrap.setAttribute("role", "region");
  wrap.setAttribute("aria-label", ariaLabel);
  wrap.tabIndex = 0;
  const el = element("table");
  const header = element("thead");
  const definitions = element("tr");
  columns.forEach((name) => {
    const heading = element("th", name);
    heading.scope = "col";
    definitions.append(heading);
  });
  header.append(definitions);
  const body = element("tbody");
  rows.forEach((row) => {
    const tr = element("tr");
    columns.forEach((name) => {
      const cell = element("td");
      cell.append(shownValue(row[name]));
      tr.append(cell);
    });
    body.append(tr);
  });
  el.append(header, body);
  wrap.append(el);
  return wrap;
}

function showDataset(data) {
  state.dataset = data;
  showResult(null);
  if (!data) {
    get("current").hidden = get("inspect").hidden = true;
    return;
  }
  const profile = data.profile;
  state.datasets.set(data.dataset_id, profile.filename);
  const selector = get("dataset-list");
  selector.replaceChildren(...Array.from(state.datasets, ([id, name]) => new Option(name, id)));
  selector.value = data.dataset_id;
  get("current").hidden = get("inspect").hidden = false;
  const delimiter = {",": "comma", ";": "semicolon", "\t": "tab"}[profile.delimiter];
  get("dataset-metadata").textContent = [
    `${profile.row_count.toLocaleString()} rows`,
    `${profile.column_count.toLocaleString()} columns`,
    profile.encoding.toUpperCase(),
    delimiter,
    `${profile.skipped_blank_records} blank records skipped`,
  ].join(" · ");
  get("schema-hint").textContent = profile.needs_schema_review
    ? "Uploaded columns remain text. Review the proposed types before numeric or date analysis."
    : "The typed view uses the confirmed schema. The raw CSV stays unchanged.";
  const columns = profile.columns;
  const options = profile.schema.import_options;
  get("profile").replaceChildren(table(
    ["name", "type", "proposed_type", "null_count", "min", "max"], columns, "Schema and missing values",
  ));
  get("preview").replaceChildren(table(
    columns.map((item) => item.name), profile.preview, "Raw data preview",
  ));
  get("decimal").value = options.decimal_separator ?? "";
  get("thousands").value = options.thousands_separator ?? "";
  get("date-format").value = options.date_format;
  get("blank-null").checked = options.null_markers.includes("");
  get("null-markers").value = options.null_markers.filter(Boolean).join(",");
  get("schema-columns").replaceChildren(...columns.map((column, index) => {
    const group = element("div");
    const label = element("label", column.name);
    const select = element("select");
    select.id = `kind-${index}`;
    label.htmlFor = select.id;
    select.append(...["string", "integer", "decimal", "boolean", "date"].map((kind) => new Option(kind, kind)));
    select.value = column.type;
    group.append(label, select, element("small", `Proposed type: ${column.proposed_type}`));
    return group;
  }));
}

function exportLink(analysisId, format, label, itemId, inline = false) {
  const link = element("a", label, "button secondary");
  const params = new URLSearchParams({format});
  if (itemId) params.set("item_id", itemId);
  if (inline) params.set("inline", "true");
  link.href = `/api/v1/analyses/${analysisId}/export?${params}`;
  return link;
}

function showResult(answer) {
  const output = get("output");
  output.replaceChildren();
  output.hidden = !answer;
  get("empty").hidden = !!answer;
  get("empty").textContent = state.dataset
    ? "Choose a sample question or ask about this dataset."
    : "Load the example or upload a CSV, then ask a question.";
  if (!answer) return;
  const resultMode = answer.mode === "demo" ? "Offline rules" : "Live AI";
  output.append(element("small", resultMode, "mode"));
  if (answer.status === "unsupported") output.append(element("h3", "Question outside this mode’s scope"));
  if (answer.status === "needs_clarification") output.append(element("h3", "More detail needed"));
  output.append(element("p", answer.explanation));
  if (answer.facts.length) {
    const facts = element("div", undefined, "facts");
    answer.facts.forEach((fact) => {
      const card = element("div", undefined, "fact");
      const label = element("small", fact.label);
      const value = element("strong", fact.value === null ? "Missing" : String(fact.value));
      const evidence = element("a", "Evidence");
      evidence.href = `#evidence-${fact.evidence_id}`;
      evidence.addEventListener("click", () => { get("trace").open = true; });
      card.append(label, value, evidence);
      facts.append(card);
    });
    output.append(facts);
  }
  answer.charts.forEach((chart, index) => {
    const figure = element("figure", undefined, "chart");
    const image = element("img");
    image.src = exportLink(answer.analysis_id, "png", "", chart.id, true).href;
    image.alt = `${chart.kind} chart — ${chart.title}`;
    const caption = element("figcaption", `${chart.title} · ${chart.missing_count} missing or unplottable values`, "hint");
    if (chart.bins.length) caption.append(` · ${chart.bins.length - 1} bins`);
    figure.append(image, caption, exportLink(
      answer.analysis_id, "png", answer.charts.length > 1 ? `Download PNG ${index + 1}` : "Download PNG", chart.id,
    ));
    output.append(figure);
  });
  answer.tables.forEach((item, index) => {
    if (!item.rows.length && item.omitted_rows) return;
    const detail = element("section");
    detail.append(element("h3", answer.tables.length === 1 ? "Result table" : `Result table ${index + 1}`));
    detail.append(table(item.columns.map((column) => column.name), item.rows, `Result table ${index + 1}`));
    if (item.omitted_rows) detail.append(element("p", `${item.omitted_rows} rows or groups omitted.`, "hint"));
    detail.append(exportLink(answer.analysis_id, "csv", "Download spreadsheet CSV", item.id));
    output.append(detail);
  });
  if (answer.warnings.length) {
    const warnings = element("ul", undefined, "warnings");
    warnings.append(...answer.warnings.map((warning) => element("li", warning)));
    output.append(warnings);
  }
  const trace = element("details");
  trace.id = "trace";
  trace.append(element("summary", "Operation trace and evidence"));
  trace.append(element("p", `${answer.execution.tool_calls} tool calls · ${answer.execution.model_calls} model calls`, "hint"));
  answer.evidence.forEach((item) => {
    const block = element("section");
    block.id = `evidence-${item.id}`;
    const header = element("h4", item.operation.replaceAll("_", " "));
    block.append(header, element("pre", JSON.stringify({
      evidence_id: item.id, input_rows: item.row_count,
      arguments: item.arguments, details: item.details,
    }, null, 2)));
    trace.append(block);
  });
  output.append(trace);
  const downloads = element("div", undefined, "actions downloads");
  downloads.append(
    exportLink(answer.analysis_id, "json", "Download JSON"),
    exportLink(answer.analysis_id, "md", "Download Markdown"),
  );
  output.append(downloads);
  if (answer.tables.length) output.append(element("small", state.spreadsheetNote));
}

function upload(file, options) {
  return new Promise((resolve, reject) => {
    const data = new FormData();
    data.set("file", file);
    data.set("options_json", JSON.stringify(options));
    const xhr = new XMLHttpRequest();
    state.upload = xhr;
    xhr.open("POST", "/api/v1/datasets");
    xhr.setRequestHeader("X-CSRF-Token", state.csrf);
    const progress = get("upload-progress");
    const cancel = get("cancel-upload");
    progress.removeAttribute("value");
    progress.hidden = cancel.hidden = false;
    xhr.upload.addEventListener("progress", (event) => {
      if (event.lengthComputable) progress.value = (event.loaded / event.total) * 100;
    });
    xhr.addEventListener("load", () => {
      try {
        const data = parseResponse(xhr.responseText);
        if (xhr.status < 200 || xhr.status >= 300) throw apiError(data);
        resolve(data);
      } catch (error) {
        reject(error);
      }
    });
    xhr.addEventListener("error", () => reject(new Error("The upload failed. Check the local server and retry.")));
    xhr.addEventListener("abort", () => reject(new DOMException("Upload cancelled", "AbortError")));
    xhr.addEventListener("loadend", () => {
      state.upload = null;
      progress.hidden = cancel.hidden = true;
    });
    xhr.send(data);
  });
}

get("example").addEventListener("click", () => action(
  "Loading the synthetic sales example…", async () => showDataset(await request("/api/v1/examples/sales", {method: "POST"})),
));
get("upload").addEventListener("submit", (event) => {
  event.preventDefault();
  action("Uploading and inspecting the CSV…", async () => {
    const file = get("csv-file").files[0];
    if (!file || file.size > 5 * 1024 * 1024) throw new Error("Choose a CSV file up to 5 MiB.");
    let delimiter = get("delimiter").value || null;
    if (delimiter === "tab") delimiter = "\t";
    showDataset(await upload(file, {import_options: {delimiter}}));
    get("csv-file").value = "";
  });
});
get("cancel-upload").addEventListener("click", () => state.upload?.abort());
get("dataset-list").addEventListener("change", () => action("Opening dataset…", async () => {
  showDataset(await request(`/api/v1/datasets/${get("dataset-list").value}`));
}));
get("delete").addEventListener("click", () => action("Deleting the dataset and its analyses…", async () => {
  const id = state.dataset.dataset_id;
  await request(`/api/v1/datasets/${id}`, {method: "DELETE"});
  state.datasets.delete(id);
  const next = state.datasets.keys().next().value;
  showDataset(next ? await request(`/api/v1/datasets/${next}`) : null);
}));
get("use-proposals").addEventListener("click", () => {
  state.dataset.profile.columns.forEach((column, index) => { get(`kind-${index}`).value = column.proposed_type; });
});
get("schema-form").addEventListener("submit", (event) => {
  event.preventDefault();
  action("Validating the revised schema…", async () => {
    const profile = state.dataset.profile;
    const columns = profile.columns.map((item, index) => ({name: item.name, type: get(`kind-${index}`).value}));
    const nullMarkers = get("null-markers").value.split(",").map((item) => item.trim()).filter(Boolean);
    if (get("blank-null").checked) nullMarkers.unshift("");
    const revised = await request(`/api/v1/datasets/${state.dataset.dataset_id}/schema`, {
      method: "PUT",
      body: {
        columns,
        import_options: {
          encoding: profile.encoding,
          delimiter: profile.delimiter,
          decimal_separator: get("decimal").value || null,
          thousands_separator: get("thousands").value || null,
          date_format: get("date-format").value,
          null_markers: Array.from(new Set(nullMarkers)),
        },
      },
    });
    showDataset(revised);
  });
});
get("sample").addEventListener("change", () => {
  if (get("sample").value) get("question").value = get("sample").value;
});
function showMode() {
  const live = get("provider").value === "openai_compatible";
  get("mode-label").textContent = live ? "Live AI · configured provider" : "Offline rules · no model calls";
  get("provider-disclosure").hidden = !live;
}
get("provider").addEventListener("change", showMode);
get("ask").addEventListener("submit", (event) => {
  event.preventDefault();
  action("Planning, validating and executing the analysis…", async () => {
    showResult(null);
    const answer = await request("/api/v1/analyses", {
      method: "POST",
      body: {
        dataset_id: state.dataset.dataset_id, question: get("question").value,
        mode: get("provider").value,
      },
    });
    reportProgress("Rendering verified results…");
    showResult(answer);
  });
});

request("/api/v1/sessions", {method: "POST"}).then((session) => {
  state.csrf = session.csrf_token;
  state.spreadsheetNote = session.spreadsheet_note;
  get("sample").append(...session.sample_questions.map((question) => new Option(question, question)));
  get("provider-control").hidden = session.mode !== "openai_compatible";
  if (!session.live_available) get("provider").querySelector('[value=openai_compatible]').disabled = true;
  get("provider").value = session.mode;
  showMode();
  if (session.mode === "openai_compatible" && !session.live_available) {
    get("mode-label").textContent = "Live AI · server configuration required";
    describeError(new Error("Live AI is unavailable. Select Offline rules to continue."));
  }
  controls();
}).catch((error) => {
  get("mode-label").textContent = "Local session unavailable";
  describeError(error);
});
