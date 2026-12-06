"use strict";

const POLL_MS = 5000;
const byId = (id) => document.getElementById(id);
const TOKEN = document.querySelector('meta[name="arxivdl-token"]').content;
let dialogDismissed = false;
let limitDirty = false;

function formatDuration(seconds) {
  const total = Math.max(0, Math.round(seconds));
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  if (hours >= 48) {
    return `${(hours / 24).toFixed(1)} zile (${hours} h)`;
  }
  return hours > 0 ? `${hours} h ${minutes} min` : `${minutes} min`;
}

function formatBytes(bytes) {
  const gigabytes = bytes / 1e9;
  return gigabytes >= 1 ? `${gigabytes.toFixed(1)} GB` : `${(bytes / 1e6).toFixed(0)} MB`;
}

async function request(path, body) {
  const options = body === undefined
    ? { method: "GET" }
    : {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Arxivdl": TOKEN },
        body: JSON.stringify(body),
      };
  const response = await fetch(path, options);
  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.error || `HTTP ${response.status}`);
  }
  return data;
}

function describeState(status) {
  if (status.blocked) {
    return "✖ Oprit: HTTP 403 de la arXiv";
  }
  if (!status.worker_alive) {
    return status.last_error ? `✖ Worker oprit: ${status.last_error}` : "■ Worker oprit";
  }
  if (status.continuous) {
    const where = status.mode === "night" ? "noapte" : "zi";
    return `▶ Continuu (${where}): rulează până apeși ⏸ Pauză`;
  }
  if (status.mode === "night") {
    return `▶ Noapte: rulează până la ${status.night.end} (${formatDuration(status.remaining_seconds)} rămase)`;
  }
  if (status.allowed) {
    return `▶ Zi: tranșă activă, ${formatDuration(status.remaining_seconds)} rămase`;
  }
  if (status.awaiting_approval) {
    return "⏸ Pauză: tranșa s-a încheiat, aștept aprobarea ta";
  }
  return "⏸ Pauză: ziua se descarcă doar într-o tranșă aprobată";
}

function cell(row, text) {
  const td = document.createElement("td");
  td.textContent = text;
  row.appendChild(td);
  return td;
}

function renderCategories(status) {
  const body = byId("categories");
  body.replaceChildren();
  for (const category of status.categories) {
    const row = document.createElement("tr");
    cell(row, category.code);
    cell(row, category.name);
    const done = cell(row, `${category.done} / ${status.cap}`);
    const bar = document.createElement("progress");
    bar.max = status.cap;
    bar.value = Math.min(category.done, status.cap);
    bar.setAttribute("aria-label", `${category.name}: ${category.done} din ${status.cap}`);
    done.appendChild(bar);
    cell(row, String(category.pending));
    cell(row, category.failed > 0 ? `✖ ${category.failed}` : "0");
    let harvest = category.harvested ? "✔ complet" : "… în lucru";
    if (status.harvest_failed[category.code]) {
      harvest = `✖ suspendat: ${status.harvest_failed[category.code]}`;
    }
    cell(row, harvest);
    body.appendChild(row);
  }
}

function render(status) {
  byId("state").textContent = describeState(status);
  byId("window-text").textContent =
    `Noapte ${status.night.start}–${status.night.end}: rulare continuă. ` +
    `Zi: tranșe de ${formatDuration(status.tranche.total_seconds)} cu aprobare.`;

  const tranche = status.tranche;
  const progress = byId("tranche-progress");
  progress.max = tranche.total_seconds;
  progress.value = Math.min(tranche.used_seconds, tranche.total_seconds);
  byId("tranche-text").textContent = tranche.active
    ? `▶ Folosit ${formatDuration(tranche.used_seconds)} din ${formatDuration(tranche.total_seconds)}`
    : "⏸ Nicio tranșă activă";
  byId("tranche-box").hidden = status.mode === "night" || status.continuous;
  byId("approve").disabled = status.mode === "night" || status.allowed;
  byId("continuous").disabled = status.continuous;
  byId("pause").disabled = !(status.continuous || (status.mode === "day" && status.allowed));

  byId("blocked-box").hidden = !status.blocked;
  if (status.blocked) {
    byId("blocked-text").textContent = `${status.blocked.reason} (la ${status.blocked.at} UTC)`;
  }

  byId("estimate-pdfs").textContent = String(status.estimate.pdfs);
  byId("estimate-time").textContent =
    `${formatDuration(status.estimate.seconds)} (minim ${status.pdf_interval_seconds} s per PDF)`;
  byId("estimate-space").textContent = formatBytes(status.estimate.bytes);
  if (!limitDirty) {
    byId("limit-input").value = status.cap;
  }

  const activity = status.last_action
    ? `Ultima acțiune: ${status.last_action} ${status.last_detail}`
    : "Nicio acțiune încă";
  byId("last-activity").textContent =
    status.last_error ? `${activity}. ✖ Ultima eroare: ${status.last_error}` : activity;
  byId("retry-failed").disabled = !status.categories.some((c) => c.failed > 0);

  renderCategories(status);
  updateDialog(status);
}

function updateDialog(status) {
  const dialog = byId("approval");
  if (!status.awaiting_approval) {
    dialogDismissed = false;
    if (dialog.open) {
      dialog.close();
    }
    return;
  }
  if (!dialog.open && !dialogDismissed) {
    dialog.showModal();
    byId("approval-yes").focus();
  }
}

function showError(error) {
  byId("state").textContent = `✖ ${error.message}`;
}

async function refresh() {
  try {
    render(await request("/api/status"));
  } catch (error) {
    showError(new Error(`Serverul nu răspunde (${error.message})`));
  }
}

async function act(path, body = {}) {
  try {
    render(await request(path, body));
  } catch (error) {
    showError(error);
  }
}

function wire() {
  byId("approve").addEventListener("click", () => act("/api/approve"));
  byId("pause").addEventListener("click", () => act("/api/pause"));
  byId("continuous").addEventListener("click", () => act("/api/continuous"));
  byId("clear-block").addEventListener("click", () => act("/api/clear-block"));
  byId("retry-failed").addEventListener("click", () => act("/api/retry-failed"));
  byId("shutdown").addEventListener("click", async () => {
    if (!window.confirm("Oprești aplicația? Descărcarea se reia de unde a rămas la următoarea pornire.")) {
      return;
    }
    await request("/api/shutdown", {}).catch(() => null);
    byId("state").textContent = "■ Aplicația s-a oprit. Poți închide fereastra.";
    clearInterval(timer);
  });

  const input = byId("limit-input");
  input.addEventListener("input", () => {
    limitDirty = true;
  });
  byId("limit-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const error = byId("limit-error");
    const value = Number(input.value);
    if (!Number.isInteger(value) || value < 1) {
      error.textContent = "Introdu un număr întreg de cel puțin 1.";
      input.setAttribute("aria-invalid", "true");
      input.focus();
      return;
    }
    try {
      render(await request("/api/limit", { value }));
      error.textContent = "";
      input.removeAttribute("aria-invalid");
      limitDirty = false;
    } catch (failure) {
      error.textContent = failure.message;
      input.setAttribute("aria-invalid", "true");
    }
  });

  const dialog = byId("approval");
  byId("approval-yes").addEventListener("click", () => {
    dialog.close();
    act("/api/approve");
  });
  byId("approval-continuous").addEventListener("click", () => {
    dialog.close();
    act("/api/continuous");
  });
  byId("approval-no").addEventListener("click", () => {
    dialogDismissed = true;
    dialog.close();
  });
  dialog.addEventListener("cancel", () => {
    dialogDismissed = true;
  });
  dialog.addEventListener("close", () => {
    byId("approve").focus();
  });
}

wire();
refresh();
const timer = setInterval(refresh, POLL_MS);
