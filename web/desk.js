"use strict";

const root = "/holiday-rush";
const site = "LOC-WARE-001";
const byId = (id) => document.getElementById(id);
const numbers = new Intl.NumberFormat("en-US");
const quantities = new Intl.NumberFormat("en-US", { maximumFractionDigits: 12 });
const dates = new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeZone: "UTC" });
const clocks = new Intl.DateTimeFormat("en-GB", { timeStyle: "short", timeZone: "UTC" });
const percent = (value) => `${value.toFixed(1)}%`;
const state = {
  day: "2026-12-11", suppliers: null, activeSupplier: null,
  supplierRefresh: 0, outstandingRefresh: 0, lotRefresh: 0, weatherRefresh: 0,
};

function element(tag, value = "", style = "") {
  const node = document.createElement(tag);
  if (style) node.className = style;
  if (value !== "") node.textContent = value;
  return node;
}

function note(message, error = false) {
  return element("p", message, error ? "empty error" : "empty");
}

function dayLabel(day) {
  return dates.format(new Date(`${day.slice(0, 10)}T12:00:00Z`));
}

async function read(path, query = {}) {
  const params = new URLSearchParams(query);
  const response = await fetch(`${root}${path}?${params}`, { credentials: "same-origin" });
  if (!response.ok) throw new Error(`Warehouse service returned ${response.status}.`);
  return response.json();
}

function totals(rows) {
  return rows.reduce((sum, row) => ({
    due: sum.due + row.dueOrders,
    scored: sum.scored + row.scoredOrders,
    onTime: sum.onTime + row.onTimeOrders,
    short: sum.short + row.stillIncomplete,
    unscored: sum.unscored + row.unscored,
  }), { due: 0, scored: 0, onTime: 0, short: 0, unscored: 0 });
}

function renderSuppliers() {
  const body = byId("supplier-body");
  const message = byId("supplier-summary");
  if (!state.suppliers) { body.replaceChildren(); return; }

  const all = state.suppliers;
  const sum = totals(all);
  byId("on-time-rate").textContent = sum.scored ? percent(100 * sum.onTime / sum.scored) : "—";
  byId("on-time-detail").textContent = sum.scored ? `${numbers.format(sum.onTime)} of ${numbers.format(sum.scored)} scored orders` : "No scorable orders for this date";
  byId("short-orders").textContent = numbers.format(sum.short);
  const matching = byId("supplier-filter").value === "incomplete" ? all.filter((row) => row.stillIncomplete > 0) : all;
  message.textContent = !all.length ? "No orders were due by this review date." :
    `${matching.length} of ${all.length} suppliers · ${numbers.format(sum.due)} due orders${sum.unscored ? ` · ${sum.unscored} unscored` : ""}`;
  const ordered = [...matching].sort((left, right) => (left.onTimePercent ?? 101) - (right.onTimePercent ?? 101) || left.supplierName.localeCompare(right.supplierName));
  const rows = ordered.map((item) => {
    const row = element("tr");
    const supplierName = item.supplierName || item.supplierId;
    const name = element("th", item.stillIncomplete ? "" : supplierName);
    name.scope = "row";
    if (item.stillIncomplete) {
      const button = element("button", supplierName, "supplier-detail");
      button.type = "button";
      button.id = `outstanding-${item.supplierId}`;
      button.setAttribute("aria-controls", "outstanding-panel");
      button.setAttribute("aria-label", `View outstanding orders from ${supplierName}`);
      button.setAttribute("aria-expanded", String(item.supplierId === state.activeSupplier));
      button.addEventListener("click", () => {
        if (state.activeSupplier === item.supplierId) closeOutstanding(true);
        else openOutstanding(item.supplierId, supplierName);
      });
      name.append(button);
    }
    const rate = element("td");
    if (item.onTimePercent === null) rate.textContent = "Unscored";
    else {
      const meter = element("progress", "", item.onTimePercent < 80 ? "warn" : "");
      meter.max = 100;
      meter.value = item.onTimePercent;
      meter.setAttribute("aria-label", `${item.supplierName} on-time rate`);
      const text = element("span", percent(item.onTimePercent));
      const indicator = element("div", "", "rate-cell");
      indicator.append(meter, text);
      rate.append(indicator);
    }
    row.append(name, rate, element("td", numbers.format(item.dueOrders), "num"), element("td", numbers.format(item.deliveredLate), "num"),
      element("td", numbers.format(item.stillIncomplete), item.stillIncomplete ? "num flag" : "num"));
    return row;
  });
  if (all.length && !matching.length) message.append(" · No suppliers match this filter.");
  body.replaceChildren(...rows);
}

function closeOutstanding(restoreFocus = false) {
  const previous = byId(`outstanding-${state.activeSupplier}`);
  previous?.setAttribute("aria-expanded", "false");
  if (restoreFocus) previous?.focus();
  state.activeSupplier = null;
  state.outstandingRefresh += 1;
  byId("outstanding-panel").hidden = true;
  byId("outstanding-orders").replaceChildren();
}

function orderCard(order) {
  const card = element("article", "", "outstanding-order");
  const header = element("header");
  header.append(element("h4", order.orderId), element("span", `Due ${dayLabel(order.dueDate)}`));
  card.append(header);
  for (const line of order.lines) {
    const row = element("div", "", "outstanding-line");
    row.dataset.line = line.lineId;
    const identity = element("div", "", "outstanding-item");
    const reference = line.lineNumber === null ? line.productId : `${line.productId} · Line ${line.lineNumber}`;
    identity.append(element("strong", line.productName || line.productId), element("small", reference));
    const amounts = element("dl", "", "outstanding-quantities");
    for (const [label, value] of [["Ordered", line.ordered], ["Received", line.received], ["Still due", line.short]]) {
      const quantity = element("div");
      quantity.append(element("dt", label), element("dd", `${quantities.format(value)} ${line.unit}`));
      amounts.append(quantity);
    }
    row.append(identity, amounts);
    card.append(row);
  }
  return card;
}

async function loadLeadTimes(supplierId, day, generation) {
  const values = byId("lead-time-values");
  const message = byId("lead-time-status");
  values.hidden = true;
  values.replaceChildren();
  message.textContent = "Reading full receipt dates.";
  try {
    const result = await read("/suppliers/lead-times", { warehouse: site, asOf: day, supplier: supplierId });
    if (generation !== state.outstandingRefresh) return;
    const { completedOrders, medianDays, p90Days } = result.leadTimes;
    if (!completedOrders) {
      message.textContent = "No completed due orders for this supplier on the review date.";
      return;
    }
    message.textContent = "Calendar days from order placement to full receipt. P90 is shown from five completed orders.";
    const fields = [
      ["Completed orders", numbers.format(completedOrders)],
      ["Median", `${numbers.format(medianDays)} days`],
      ["90th percentile", p90Days === null ? "—" : `${numbers.format(p90Days)} days`],
    ];
    for (const [name, value] of fields) {
      const item = element("div");
      item.append(element("dt", name), element("dd", value));
      values.append(item);
    }
    values.hidden = false;
  } catch {
    if (generation === state.outstandingRefresh) message.textContent = "Receipt history is unavailable.";
  }
}

async function openOutstanding(supplierId, supplierName) {
  const previous = byId(`outstanding-${state.activeSupplier}`);
  previous?.setAttribute("aria-expanded", "false");
  state.activeSupplier = supplierId;
  byId(`outstanding-${supplierId}`).setAttribute("aria-expanded", "true");
  const generation = ++state.outstandingRefresh;
  const day = state.day;
  const panel = byId("outstanding-panel");
  const header = byId("outstanding-heading");
  const message = byId("outstanding-status");
  const orders = byId("outstanding-orders");
  header.textContent = `${supplierName} outstanding orders`;
  message.textContent = "Reading purchase order lines.";
  orders.replaceChildren();
  panel.hidden = false;
  panel.scrollIntoView({ block: "start" });
  header.focus({ preventScroll: true });
  void loadLeadTimes(supplierId, day, generation);
  try {
    const result = await read("/suppliers/outstanding", { warehouse: site, asOf: day, supplier: supplierId });
    if (generation !== state.outstandingRefresh) return;
    orders.replaceChildren(...result.orders.map(orderCard));
    if (document.activeElement === header) panel.scrollIntoView({ block: "start" });
    const count = result.orders.length;
    message.textContent = count ? `${count} purchase ${count === 1 ? "order" : "orders"} · As of ${dayLabel(day)}` : "No orders are outstanding on this review date.";
  } catch {
    if (generation === state.outstandingRefresh) message.textContent = "Order details are unavailable. Reopen the supplier to retry.";
  }
}

async function refreshSuppliers() {
  const generation = ++state.supplierRefresh;
  closeOutstanding();
  state.suppliers = null;
  renderSuppliers();
  byId("on-time-rate").textContent = "—";
  byId("on-time-detail").textContent = "Reading due orders";
  byId("short-orders").textContent = "—";
  byId("supplier-summary").textContent = "Reading due purchase orders.";
  try {
    const result = await read("/suppliers/performance", { warehouse: site, asOf: state.day });
    if (generation !== state.supplierRefresh) return;
    state.suppliers = result.suppliers;
    renderSuppliers();
  } catch {
    if (generation !== state.supplierRefresh) return;
    state.suppliers = null;
    renderSuppliers();
    byId("supplier-summary").textContent = "Supplier data is unavailable. Select the review date again to retry.";
    byId("on-time-rate").textContent = "—";
    byId("on-time-detail").textContent = "Supplier data unavailable";
    byId("short-orders").textContent = "—";
  }
}

const lotLabels = {
  eligible: "Eligible",
  insideShipWindow: "Inside hold window",
  expired: "Already expired",
  noStock: "No available units",
  held: "Held by status",
  missingExpiry: "Expiry missing",
  invalidReservation: "Reservation mismatch",
};

function renderLot(data) {
  const result = byId("lot-result");
  result.dataset.status = data.status;
  result.dataset.product = data.productId;
  const cutoff = element("p", `Hold through ${dayLabel(data.holdThrough)} · 21 days from review date`, "lot-meta");
  if (data.selected) {
    const lot = data.selected;
    const head = element("div", "", "lot-line");
    head.append(element("strong", `${numbers.format(lot.availableQuantity)} ${lot.unit === "Each" ? "units" : lot.unit.toLowerCase()} available`),
      element("span", `Expires ${dayLabel(lot.expirationTimestamp)}`, "pill"));
    const identification = lot.lotNumber ? `Lot ${lot.lotNumber}` : `Source record ${lot.recordUid}`;
    result.replaceChildren(head, cutoff, element("span", identification, "source-id"));
  } else {
    result.replaceChildren(element("strong", "No eligible lot"), cutoff,
      element("p", "Verify stock or choose another product before releasing this item.", "lot-meta"));
  }
  const reasons = Object.entries(lotLabels).filter(([key]) => data.lots[key] || key === "eligible");
  const counts = reasons.map(([key, title]) => {
    const item = element("div");
    item.append(element("dt", title), element("dd", data.lots[key]));
    return item;
  });
  byId("lot-counts").replaceChildren(...counts);
  byId("lot-counts").hidden = false;
}

async function refreshLot() {
  const product = byId("product");
  if (product.disabled) return;
  const generation = ++state.lotRefresh;
  const result = byId("lot-result");
  result.dataset.status = "loading";
  delete result.dataset.product;
  result.replaceChildren(note("Evaluating stock for the selected product."));
  byId("lot-counts").hidden = true;
  try {
    const lot = await read(`/inventory/next-lot/${encodeURIComponent(product.value)}`, { warehouse: site, asOf: state.day });
    if (generation === state.lotRefresh) renderLot(lot);
  } catch {
    if (generation !== state.lotRefresh) return;
    byId("lot-result").dataset.status = "error";
    byId("lot-result").replaceChildren(note("Unable to evaluate the lot. Recheck the product or review date.", true));
    byId("lot-counts").hidden = true;
  }
}

function renderWeather(data) {
  const box = byId("weather-result");
  const isReplay = data.mode === "replay";
  const fresh = isReplay || (data.observedAt && Date.now() - Date.parse(data.observedAt) <= 3 * 60 * 60 * 1000);
  const label = isReplay ? "Synthetic scenario replay" : "U.S. National Weather Service";
  if (data.status === "missing") {
    byId("humidity-summary").textContent = "—";
    byId("humidity-summary-note").textContent = "No reading in this source";
    box.replaceChildren(note(isReplay ? "The replay has no readings on this date." : "No recent NWS observation has been collected for this demo."));
    return;
  }
  const text = percent(data.currentRh);
  const stateLabel = !fresh ? "Last reading is stale" : data.status === "elevated" ? "Elevated outdoors" : "Below the alert level";
  byId("humidity-summary").textContent = text;
  byId("humidity-summary-note").textContent = fresh ? label : "Stale NWS observation";
  const strip = element("div", "", "weather-reading");
  strip.append(element("strong", text), element("span", stateLabel, !fresh || data.status === "elevated" ? "pill warn" : "pill"));

  const readings = [...data.readings].reverse();
  const plot = element("div", "", "plot");
  plot.setAttribute("role", "img");
  plot.setAttribute("aria-label", `Outdoor humidity observations in UTC. ${readings.map((row) => `${clocks.format(new Date(row.at))} ${percent(row.rh)}`).join(", ")}. Alert line at ${data.openAt} percent.`);
  for (const row of readings) {
    const mark = element("span", "", `plot-bar${row.rh >= data.openAt ? " elevated" : ""}`);
    mark.style.setProperty("--rh", `${row.rh}%`);
    mark.title = `${clocks.format(new Date(row.at))} UTC · ${percent(row.rh)}`;
    plot.append(mark);
  }
  const times = element("div", "", "plot-label");
  times.append(element("span", `${clocks.format(new Date(readings[0].at))} UTC`), element("span", `Alert at ${data.openAt}%`),
    element("span", `${clocks.format(new Date(data.observedAt))} UTC`));
  const source = element("p", `${label} · ${dayLabel(data.observedAt)}`, "weather-source");
  box.replaceChildren(strip, plot, times, source);
  if (data.issueUid) {
    const action = element("div", "", "weather-alert");
    action.append(element("strong", data.issueStatus === "open" ? "SCO issue open" : "Most recent SCO issue"),
      element("span", "Confirm indoor humidity and inspect draft-prone storage zones."), element("span", data.issueUid, "source-id"));
    box.append(action);
  }
}

async function refreshWeather() {
  const generation = ++state.weatherRefresh;
  byId("humidity-summary").textContent = "—";
  byId("humidity-summary-note").textContent = "Reading source";
  byId("weather-result").replaceChildren(note("Reading the selected weather source."));
  try {
    const body = await read("/weather", { source: byId("weather-source").value, asOf: state.day });
    if (generation === state.weatherRefresh) renderWeather(body);
  } catch {
    if (generation !== state.weatherRefresh) return;
    byId("humidity-summary").textContent = "—";
    byId("humidity-summary-note").textContent = "Weather feed unavailable";
    byId("weather-result").replaceChildren(note("Weather history is unavailable. Switch sources to retry.", true));
  }
}

async function useCatalog() {
  const select = byId("product");
  try {
    const catalog = await read("/catalog");
    select.replaceChildren(...catalog.products.map(({ id, name }) => new Option(`${name} · ${id}`, id)));
    if (!select.options.length) { select.append(new Option("No products")); return; }
    if (catalog.products.some((product) => product.id === "PART004")) select.value = "PART004";
    select.disabled = false;
    await refreshLot();
  } catch {
    select.replaceChildren(new Option("Catalog unavailable"));
    byId("lot-result").replaceChildren(note("Unable to load the product catalog.", true));
  }
}

function refreshDate() {
  const value = byId("as-of").value;
  if (!value) {
    byId("date-note").textContent = `Showing ${dayLabel(state.day)} while this field is empty`;
    return;
  }
  state.day = value;
  byId("date-note").textContent = value === "2026-12-11" ? "CrunchCo contest snapshot" : `Review as of ${dayLabel(value)}`;
  refreshLot();
  refreshSuppliers();
  refreshWeather();
}

byId("as-of").addEventListener("change", refreshDate);
byId("product").addEventListener("change", refreshLot);
byId("weather-source").addEventListener("change", refreshWeather);
byId("supplier-filter").addEventListener("change", renderSuppliers);
byId("close-outstanding").addEventListener("click", () => closeOutstanding(true));
byId("outstanding-panel").addEventListener("keydown", (event) => {
  if (event.key === "Escape") closeOutstanding(true);
});
byId("show-incomplete").addEventListener("click", () => {
  byId("supplier-filter").value = "incomplete";
  renderSuppliers();
  byId("suppliers").scrollIntoView();
  byId("supplier-filter").focus({ preventScroll: true });
});

useCatalog();
refreshSuppliers();
refreshWeather();
