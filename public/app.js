const numericControls = ["requestCount", "spansPerRequest", "rolloutPercent", "batchSize"];
const booleanControls = ["traceOverrideEnabled", "overrideIncludesPath", "prefixEnabled"];
const allControls = [...numericControls, ...booleanControls];
const formatter = new Intl.NumberFormat("en-US");

const state = {
  model: null,
  telemetry: null,
  activeTab: "traces",
  request: 0,
  timer: null,
};

function byId(id) {
  return document.getElementById(id);
}

function values() {
  const result = {};
  for (const name of numericControls) result[name] = Number(byId(name).value);
  for (const name of booleanControls) result[name] = byId(name).checked;
  return result;
}

function formatControl(name, value) {
  if (name === "rolloutPercent") return `${value}%`;
  return formatter.format(value);
}

function updateControls() {
  for (const name of numericControls) {
    const input = byId(name);
    const value = Number(input.value);
    byId(`${name}-output`).textContent = formatControl(name, value);
    const progress = ((value - Number(input.min)) / (Number(input.max) - Number(input.min))) * 100;
    input.style.background =
      `linear-gradient(90deg, var(--orange) ${progress}%, #ddd8cb ${progress}%)`;
  }
}

function loadQuery() {
  const params = new URLSearchParams(window.location.search);
  for (const name of numericControls) {
    if (!params.has(name) || !Number.isFinite(Number(params.get(name)))) continue;
    const input = byId(name);
    input.value = String(
      Math.max(Number(input.min), Math.min(Number(input.max), Number(params.get(name)))),
    );
  }
  for (const name of booleanControls) {
    if (params.has(name)) byId(name).checked = params.get(name) === "true";
  }
}

function query() {
  return new URLSearchParams(
    Object.entries(values()).map(([key, value]) => [key, String(value)]),
  ).toString();
}

function pathOf(url) {
  try {
    return new URL(url).pathname || "/";
  } catch {
    return url;
  }
}

function percentage(bps, places = 2) {
  return `${(bps / 100).toFixed(places)}%`;
}

function renderModel(model) {
  state.model = model;
  const traces = model.signals.traces;
  const metrics = model.signals.metrics;
  const logs = model.signals.logs;
  const summary = model.summary;
  const config = model.configuration;
  const failed = traces.statusCode !== 200;

  byId("signal-score").textContent = `${summary.healthySignals} / 3`;
  byId("hero-trace-status").textContent = `HTTP ${traces.statusCode}`;
  byId("trace-light-row").classList.toggle("light-fail", failed);
  byId("trace-coverage").textContent = percentage(summary.traceCoverageBps);
  byId("hero-rejected-spans").textContent = formatter.format(summary.rejectedSpans);
  byId("hero-affected-requests").textContent = formatter.format(summary.affectedRequests);
  byId("hero-rejected-batches").textContent = formatter.format(summary.rejectedBatches);

  byId("general-endpoint").textContent = config.OTEL_EXPORTER_OTLP_ENDPOINT;
  byId("trace-override").textContent =
    config.OTEL_EXPORTER_OTLP_TRACES_ENDPOINT ?? "(unset)";
  byId("trace-override-line").classList.toggle(
    "active-line",
    config.OTEL_EXPORTER_OTLP_TRACES_ENDPOINT !== null,
  );
  byId("precedence-badge").textContent =
    config.precedence === "signal-specific" ? "signal-specific wins" : "general base wins";

  byId("trace-source").textContent =
    traces.source === "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT"
      ? "…TRACES_ENDPOINT"
      : "…OTLP_ENDPOINT";
  byId("trace-policy").textContent =
    traces.pathPolicy === "used-as-is" ? "use as-is" : "append signal path";
  byId("trace-route-code").textContent = traces.statusCode;
  byId("trace-effective-path").textContent = pathOf(traces.endpoint);
  byId("trace-door-sign").textContent = failed ? "route not found" : "accepted";
  const traceCard = document.querySelector(".traces-card");
  traceCard.classList.toggle("failed", failed);
  traceCard.querySelector(".door").classList.toggle("open", !failed);

  byId("metrics-effective-path").textContent = pathOf(metrics.endpoint);
  byId("logs-effective-path").textContent = pathOf(logs.endpoint);
  byId("actual-trace-endpoint").textContent = traces.endpoint;
  byId("expected-trace-endpoint").textContent = traces.expectedEndpoint;
  byId("missing-suffix").textContent = failed ? "/v1/traces" : "none";

  byId("dial-coverage").textContent = percentage(summary.traceCoverageBps, 0);
  const circumference = 2 * Math.PI * 62;
  byId("dial-progress").style.strokeDasharray = String(circumference);
  byId("dial-progress").style.strokeDashoffset =
    String(circumference * (1 - summary.traceCoverageBps / 10000));
  byId("total-spans").textContent = formatter.format(summary.totalSpans);
  byId("rejected-spans").textContent = formatter.format(summary.rejectedSpans);
  byId("metrics-accepted").textContent = formatter.format(metrics.acceptedRecords);
  byId("logs-accepted").textContent = formatter.format(logs.acceptedRecords);

  byId("query-trace-path").textContent = pathOf(traces.endpoint);
  byId("query-metrics-path").textContent = pathOf(metrics.endpoint);
  byId("query-logs-path").textContent = pathOf(logs.endpoint);
  const traceQuery = byId("trace-query-row");
  traceQuery.classList.toggle("bad", failed);
  traceQuery.querySelector("span").textContent =
    traces.source === "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT" ? "specific" : "general";
  traceQuery.querySelector("b").textContent = traces.statusCode;
}

function renderPayload() {
  const payload = state.telemetry?.[state.activeTab];
  byId("payload-json").querySelector("code").textContent =
    payload ? JSON.stringify(payload, null, 2) : "Resolving endpoint configuration…";
}

function selectTab(name) {
  state.activeTab = name;
  for (const tab of document.querySelectorAll(".payload-tab")) {
    const active = tab.dataset.tab === name;
    tab.classList.toggle("active", active);
    tab.setAttribute("aria-selected", String(active));
  }
  renderPayload();
}

async function refresh() {
  const requestNumber = ++state.request;
  const params = query();
  history.replaceState(null, "", `${window.location.pathname}?${params}`);
  try {
    const [modelResponse, telemetryResponse] = await Promise.all([
      fetch(`/api/simulate?${params}`, { headers: { Accept: "application/json" } }),
      fetch(`/api/telemetry?${params}`, { headers: { Accept: "application/json" } }),
    ]);
    if (!modelResponse.ok || !telemetryResponse.ok) throw new Error("model request failed");
    const [model, telemetry] = await Promise.all([modelResponse.json(), telemetryResponse.json()]);
    if (requestNumber !== state.request) return;
    state.telemetry = telemetry;
    renderModel(model);
    renderPayload();
  } catch (error) {
    if (requestNumber !== state.request) return;
    byId("payload-json").querySelector("code").textContent =
      `The Pkl model could not be reached: ${error.message}`;
  }
}

function schedule() {
  updateControls();
  window.clearTimeout(state.timer);
  state.timer = window.setTimeout(refresh, 90);
}

loadQuery();
updateControls();

for (const name of allControls) {
  byId(name).addEventListener("input", schedule);
}

for (const tab of document.querySelectorAll(".payload-tab")) {
  tab.addEventListener("click", () => selectTab(tab.dataset.tab));
}

refresh();
