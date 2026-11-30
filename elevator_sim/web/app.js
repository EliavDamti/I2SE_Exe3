"use strict";

const COLORS = ["#4cc9f0", "#f72585", "#b5e48c", "#ffb703", "#9b5de5", "#06d6a0", "#ef476f", "#118ab2",
  "#f4a261", "#90e0ef", "#e9c46a", "#c77dff", "#80ed99", "#ff8fab", "#a0c4ff", "#fdffb6"];
const $ = (id) => document.getElementById(id);

const QUICK = [
  ["Floors", "building.floors", 2, 80, 1],
  ["Elevators", "elevators.count", 1, 16, 1],
  ["Capacity", "elevators.capacity", 1, 40, 1],
  ["Max speed (m/s)", "elevators.max_speed_mps", 0.5, 10, 0.1],
  ["Duration (s)", "simulation.duration_s", 30, 7200, 30],
  ["Traffic seed", "traffic.seed", 0, 99999, 1],
];

let cfg = null;
let presets = [];
let algorithms = [];
let uploaded = null;
let replay = null;
let ranWith = null;
let idx = null;
let playing = false;
let tNow = 0;
let lastTs = 0;

function getPath(o, p) { return p.split(".").reduce((a, k) => (a == null ? a : a[k]), o); }
function setPath(o, p, v) {
  const ks = p.split(".");
  const last = ks.pop();
  ks.reduce((a, k) => a[k], o)[last] = v;
}
const clone = (o) => JSON.parse(JSON.stringify(o));
const fmtT = (s) => `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
const f1 = (x) => (x == null ? "-" : Number(x).toFixed(1));

function banner(msg, kind) {
  const b = $("banner");
  if (!msg) { b.hidden = true; return; }
  b.textContent = msg;
  b.className = "banner" + (kind ? " " + kind : "");
  b.hidden = false;
}

async function api(path, body) {
  const res = await fetch(path, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : undefined);
  const data = await res.json().catch(() => ({ error: "Invalid server response" }));
  if (!res.ok) throw new Error(data.error || res.statusText);
  return data;
}

function busy(btn, on, label) {
  btn.disabled = on;
  if (on) { btn.dataset.label = btn.textContent; btn.innerHTML = `<span class="spin"></span>${label}`; }
  else if (btn.dataset.label) btn.textContent = btn.dataset.label;
}

/* ------------------------------------------------------------------ configuration form */
function buildQuick() {
  const box = $("quickParams");
  box.innerHTML = "";
  for (const [label, path, min, max, step] of QUICK) {
    const l = document.createElement("label");
    l.className = "field";
    l.innerHTML = `<span>${label}</span><input type="number" min="${min}" max="${max}" step="${step}" data-path="${path}">`;
    box.appendChild(l);
  }
  box.querySelectorAll("input").forEach((inp) => inp.addEventListener("change", () => {
    let v = parseFloat(inp.value);
    if (Number.isNaN(v)) return syncForm();
    if (inp.step === "1") v = Math.round(v);
    setPath(cfg, inp.dataset.path, v);
    if (inp.dataset.path === "elevators.count") cfg.elevators.start_floors = null;
    syncForm();
  }));
}

function syncForm() {
  document.querySelectorAll("#quickParams input").forEach((i) => { i.value = getPath(cfg, i.dataset.path); });
  $("parking").value = cfg.allocation.parking.policy;
  $("wNew").value = cfg.allocation.weights.new_passenger;
  $("wOld").value = cfg.allocation.weights.existing_passengers;
  $("espHost").value = cfg.allocation.remote.host;
  $("espPort").value = cfg.allocation.remote.port;
  $("algorithm").value = cfg.allocation.algorithm;
  $("espBox").hidden = cfg.allocation.algorithm !== "esp32";
  $("json").value = JSON.stringify(cfg, null, 2);
  $("scenarioName").textContent = cfg.meta.name + (cfg.meta.description ? " - " + cfg.meta.description : "");
  if (replay) {
    const stale = ranWith !== JSON.stringify(cfg);
    $("resultTitle").textContent = `Results - ${replay.algorithm} on "${replay.config.meta.name}"` + (stale ? " (outdated - press Run)" : "");
  }
}

function scaledConfig() {
  const c = clone(cfg);
  const k = parseFloat($("intensity").value);
  c.traffic.phases.forEach((p) => { p.rate_per_min = +(p.rate_per_min * k).toFixed(3); });
  return c;
}

function wireForm() {
  $("preset").addEventListener("change", () => {
    const p = presets.find((x) => x.file === $("preset").value);
    cfg = clone(p.config);
    syncForm();
    $("compare").hidden = true;
  });
  $("algorithm").addEventListener("change", () => { cfg.allocation.algorithm = $("algorithm").value; syncForm(); });
  $("parking").addEventListener("change", () => { cfg.allocation.parking.policy = $("parking").value; syncForm(); });
  $("wNew").addEventListener("change", () => { cfg.allocation.weights.new_passenger = parseFloat($("wNew").value) || 0; syncForm(); });
  $("wOld").addEventListener("change", () => { cfg.allocation.weights.existing_passengers = parseFloat($("wOld").value) || 0; syncForm(); });
  $("intensity").addEventListener("input", () => { $("intensityVal").textContent = parseFloat($("intensity").value).toFixed(2).replace(/0$/, "") + "x"; });
  $("applyJson").addEventListener("click", () => {
    try { cfg = JSON.parse($("json").value); syncForm(); banner("JSON applied.", "info"); setTimeout(() => banner(""), 1500); }
    catch (e) { banner("Invalid JSON: " + e.message); }
  });
  $("dlConfig").addEventListener("click", () => download("simulation.json", JSON.stringify(cfg, null, 2), "application/json"));
  $("reqFile").addEventListener("change", async (e) => {
    const f = e.target.files[0];
    if (!f) return;
    uploaded = await f.text();
    const n = uploaded.split(/\r?\n/).filter((l) => l.trim() && !l.startsWith("#") && /^[\d.]/.test(l)).length;
    $("reqInfo").textContent = `Using uploaded list "${f.name}" (${n} requests).`;
    $("clearReq").hidden = false;
  });
  $("clearReq").addEventListener("click", () => { uploaded = null; $("reqFile").value = ""; $("reqInfo").textContent = ""; $("clearReq").hidden = true; });
  $("runBtn").addEventListener("click", runSim);
  $("compareBtn").addEventListener("click", runCompare);
  $("play").addEventListener("click", togglePlay);
  $("timeline").addEventListener("input", () => { tNow = (parseFloat($("timeline").value) / 1000) * idx.end; render(); });
  window.addEventListener("resize", () => replay && render());
  window.addEventListener("keydown", (e) => {
    if (e.code === "Space" && replay && !/INPUT|TEXTAREA|SELECT|BUTTON/.test(document.activeElement.tagName)) { e.preventDefault(); togglePlay(); }
  });
}

function download(name, text, type) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([text], { type: type || "text/csv" }));
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

/* ------------------------------------------------------------------ run / compare */
async function runSim() {
  banner("");
  $("compare").hidden = true;
  busy($("runBtn"), true, "Simulating");
  try {
    const sent = JSON.stringify(cfg);
    const data = await api("/api/run", { config: scaledConfig(), algorithm: $("algorithm").value, requests: uploaded });
    loadReplay(data);
    ranWith = sent;
    if (data.timed_out) banner("Some passengers were not delivered before the simulation limit.");
  } catch (e) { banner(e.message); window.scrollTo({ top: 0, behavior: "smooth" }); }
  finally { busy($("runBtn"), false); }
}

async function runCompare() {
  banner("");
  busy($("compareBtn"), true, "Comparing");
  try {
    const algos = algorithms.filter((a) => a !== "esp32");
    const data = await api("/api/compare", { config: scaledConfig(), algorithms: algos, requests: uploaded });
    showCompare(data);
  } catch (e) { banner(e.message); window.scrollTo({ top: 0, behavior: "smooth" }); }
  finally { busy($("compareBtn"), false); }
}

function showCompare(data) {
  const rows = data.rows.slice().sort((a, b) => a.avg_journey_s - b.avg_journey_s);
  const best = rows[0].avg_journey_s, worst = rows[rows.length - 1].avg_journey_s;
  $("cmpInfo").textContent = `${data.requests} requests, same list for every allocator`;
  $("cmpBars").className = "bars";
  $("cmpBars").innerHTML = rows.map((r, i) => `<div class="bar ${i === 0 ? "best" : ""}"><span>${r.algorithm}</span>
    <div class="track"><div class="fill" style="width:${Math.max(4, (r.avg_journey_s / worst) * 100)}%"></div></div>
    <span>${f1(r.avg_journey_s)} s</span></div>`).join("");
  const cols = [["algorithm", "Allocator"], ["avg_journey_s", "Avg journey (s)"], ["p95_journey_s", "p95 (s)"], ["max_journey_s", "Max (s)"],
    ["avg_wait_s", "Avg wait (s)"], ["avg_ride_s", "Avg ride (s)"], ["distance_m", "Distance (m)"], ["stops", "Stops"], ["makespan_s", "Makespan (s)"]];
  $("cmpTable").innerHTML = `<thead><tr>${cols.map((c) => `<th>${c[1]}</th>`).join("")}</tr></thead><tbody>${rows.map((r) =>
    `<tr class="${r.avg_journey_s === best ? "best" : ""}">${cols.map((c) => `<td>${typeof r[c[0]] === "number" ? f1(r[c[0]]) : r[c[0]]}</td>`).join("")}</tr>`).join("")}</tbody>`;
  const gain = ((worst - best) / worst) * 100;
  $("cmpInfo").textContent += `; best "${rows[0].algorithm}" is ${gain.toFixed(0)}% faster than the worst`;
  $("compare").hidden = false;
  $("compare").scrollIntoView({ behavior: "smooth", block: "nearest" });
}

/* ------------------------------------------------------------------ replay model */
function loadReplay(data) {
  replay = data;
  const reqs = data.requests.slice().sort((a, b) => a.t - b.t || a.id - b.id);
  const served = reqs.filter((r) => r.drop != null).sort((a, b) => a.drop - b.drop);
  const picked = reqs.filter((r) => r.pickup != null).sort((a, b) => a.pickup - b.pickup);
  const pre = (arr, f) => { const out = [0]; arr.forEach((r) => out.push(out[out.length - 1] + f(r))); return out; };
  idx = {
    reqs, served, picked,
    servedT: served.map((r) => r.drop), pickedT: picked.map((r) => r.pickup), callT: data.calls.map((c) => c.t),
    journeySum: pre(served, (r) => r.drop - r.t), waitSum: pre(picked, (r) => r.pickup - r.t),
    end: data.frames[data.frames.length - 1].t,
    sparkMax: Math.max(1, ...data.frames.map((f) => f.wait.reduce((a, b) => a + b, 0))),
  };
  tNow = 0;
  $("empty").hidden = true;
  $("play").disabled = false;
  $("timeline").disabled = false;
  $("legend").innerHTML = Array.from({ length: data.config.elevators.count }, (_, i) =>
    `<span><i style="background:${COLORS[i % COLORS.length]}"></i>Car ${i}</span>`).join("");
  showResults();
  render();
  setPlaying(true);
}

function showResults() {
  const m = replay.metrics;
  $("resultTitle").textContent = `Results - ${replay.algorithm} on "${replay.config.meta.name}"`;
  const stat = (o) => `${f1(o.mean)} / ${f1(o.median)} / ${f1(o.p95)} / ${f1(o.max)}`;
  $("resultBody").innerHTML = `
    <div class="tablewrap"><table>
      <thead><tr><th>Metric</th><th>mean / median / p95 / max (s)</th></tr></thead>
      <tbody>
        <tr><td>Journey time (call to destination) - objective</td><td>${stat(m.journey_s)}</td></tr>
        <tr><td>Waiting time (call to boarding)</td><td>${stat(m.wait_s)}</td></tr>
        <tr><td>Ride time</td><td>${stat(m.ride_s)}</td></tr>
      </tbody></table></div>
    <p class="hint">${m.served}/${m.requests} passengers served - total journey time ${f1(m.total_journey_s)} s - makespan ${f1(m.makespan_s)} s - distance ${f1(m.total_distance_m)} m - ${m.total_stops} stops - allocation latency mean ${m.alloc_latency_ms.mean} ms, max ${m.alloc_latency_ms.max} ms</p>
    <div class="tablewrap"><table>
      <thead><tr><th>Car</th><th>Passengers</th><th>Stops</th><th>Distance (m)</th><th>Busy</th></tr></thead>
      <tbody>${m.cars.map((c) => `<tr><td><i style="display:inline-block;width:10px;height:10px;border-radius:3px;background:${COLORS[c.car_id % COLORS.length]};margin-right:6px"></i>Car ${c.car_id}</td><td>${c.passengers}</td><td>${c.stops}</td><td>${f1(c.distance_m)}</td><td>${(c.busy_fraction * 100).toFixed(0)}%</td></tr>`).join("")}</tbody>
    </table></div>`;
  $("downloads").innerHTML = "";
  for (const [name, key] of [["allocation.csv", "allocation_csv"], ["stops.csv", "stops_csv"], ["requests.csv", "requests_csv"]]) {
    const b = document.createElement("button");
    b.className = "ghost";
    b.textContent = name;
    b.onclick = () => download(name, replay[key]);
    $("downloads").appendChild(b);
  }
  $("results").hidden = false;
}

/* ------------------------------------------------------------------ playback */
function setPlaying(on) {
  playing = on;
  $("play").textContent = on ? "Pause" : (tNow >= idx.end ? "Replay" : "Play");
  if (on) { lastTs = performance.now(); requestAnimationFrame(tick); }
}
function togglePlay() {
  if (!replay) return;
  if (!playing && tNow >= idx.end) tNow = 0;
  setPlaying(!playing);
}
function tick(ts) {
  if (!playing) return;
  const dt = (ts - lastTs) / 1000;
  lastTs = ts;
  tNow = Math.min(idx.end, tNow + dt * parseFloat($("speed").value));
  render();
  if (tNow >= idx.end) { setPlaying(false); return; }
  requestAnimationFrame(tick);
}

function upperBound(arr, x) { // number of elements <= x
  let lo = 0, hi = arr.length;
  while (lo < hi) { const mid = (lo + hi) >> 1; if (arr[mid] <= x) lo = mid + 1; else hi = mid; }
  return lo;
}

function frameAt(t) {
  const fr = replay.frames;
  const fi = replay.frame_interval_s;
  let i = Math.min(fr.length - 1, Math.max(0, Math.floor(t / fi)));
  while (i > 0 && fr[i].t > t + 1e-9) i--;
  while (i < fr.length - 1 && fr[i + 1].t <= t + 1e-9) i++;
  const a = fr[i], b = fr[Math.min(i + 1, fr.length - 1)];
  const alpha = b.t > a.t ? Math.min(1, (t - a.t) / (b.t - a.t)) : 0;
  return { a, b, alpha };
}

/* ------------------------------------------------------------------ drawing */
function render() {
  if (!replay) return;
  drawBuilding();
  drawSpark();
  updateInfo();
  $("timeline").value = Math.round((tNow / idx.end) * 1000);
  $("clock").textContent = fmtT(tNow);
  $("clockSub").textContent = `of ${fmtT(idx.end)}  -  ${replay.algorithm}`;
  if (!playing) $("play").textContent = tNow >= idx.end ? "Replay" : "Play";
}

function drawBuilding() {
  const c = replay.config;
  const N = c.building.floors, M = c.elevators.count, lobby = c.building.lobby_floor;
  const canvas = $("building");
  const fh = Math.max(16, Math.min(34, Math.floor(560 / N)));
  const avail = Math.max(420, $("canvasWrap").clientWidth - 2);
  const shaftW = Math.max(44, Math.min(96, Math.floor((avail - 300) / M)));
  const leftW = Math.max(250, avail - M * shaftW - 40);
  const W = leftW + M * shaftW + 40, H = N * fh + 24;
  const dpr = window.devicePixelRatio || 1;
  canvas.width = W * dpr; canvas.height = H * dpr;
  canvas.style.width = W + "px"; canvas.style.height = H + "px";
  const g = canvas.getContext("2d");
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.clearRect(0, 0, W, H);
  const yTop = (f) => H - 12 - (f + 1) * fh;

  for (let f = 0; f < N; f++) {
    const y = yTop(f);
    g.fillStyle = f % 2 ? "#0d152a" : "#0b1224";
    g.fillRect(0, y, W, fh);
    g.fillStyle = f === lobby ? "#fbbf24" : "#7d8fb3";
    g.font = `${Math.min(12, fh - 5)}px ui-monospace, monospace`;
    g.textBaseline = "middle";
    g.fillText(f === lobby ? `L ${f}` : String(f).padStart(2, " "), 8, y + fh / 2);
    g.strokeStyle = "#1a2744"; g.beginPath(); g.moveTo(0, y + fh + 0.5); g.lineTo(W, y + fh + 0.5); g.stroke();
  }
  for (let k = 0; k < M; k++) {
    const x = leftW + k * shaftW;
    g.fillStyle = "#070d1b"; g.strokeStyle = "#22345a";
    roundRect(g, x + 3, 12, shaftW - 10, N * fh, 6); g.fill(); g.stroke();
  }

  // waiting passengers
  const waiting = Array.from({ length: N }, () => []);
  for (const r of idx.reqs) {
    if (r.t > tNow) break;
    if (r.pickup == null || r.pickup > tNow) waiting[r.src].push(r);
  }
  for (let f = 0; f < N; f++) {
    const y = yTop(f) + fh / 2;
    const list = waiting[f];
    const maxDots = Math.max(6, Math.floor((leftW - 70) / 24));
    list.slice(0, maxDots).forEach((r, i) => {
      const col = r.car == null ? "#64748b" : COLORS[r.car % COLORS.length];
      g.fillStyle = col;
      g.beginPath(); g.arc(52 + i * 24, y, Math.min(9, fh / 2 - 2), 0, 6.2832); g.fill();
      g.fillStyle = "#06101f"; g.font = `bold ${Math.min(11, fh - 8)}px system-ui`; g.textAlign = "center";
      g.fillText(String(r.dst), 52 + i * 24, y + 0.5); g.textAlign = "left";
    });
    if (list.length > maxDots) { g.fillStyle = "#e6edf8"; g.font = "12px system-ui"; g.fillText(`+${list.length - maxDots}`, 52 + maxDots * 24, y); }
  }

  // cars
  const { a, b, alpha } = frameAt(tNow);
  for (let k = 0; k < M; k++) {
    const ca = a.cars[k], cb = b.cars[k];
    const pos = ca[0] + (cb[0] - ca[0]) * alpha;
    const x = leftW + k * shaftW + 9;
    const w = shaftW - 24;
    const col = COLORS[k % COLORS.length];
    (ca[4] || []).forEach((f) => {
      g.fillStyle = col; g.globalAlpha = 0.85;
      const ty = yTop(f) + fh / 2;
      g.beginPath(); g.moveTo(x + w + 5, ty - 5); g.lineTo(x + w + 5, ty + 5); g.lineTo(x + w + 12, ty); g.closePath(); g.fill();
      g.globalAlpha = 1;
    });
    const y = yTop(pos) + 2;
    const h = fh - 4;
    g.fillStyle = col; roundRect(g, x, y, w, h, 4); g.fill();
    const door = ca[3] + (cb[3] - ca[3]) * (ca[1] === cb[1] ? alpha : 0);
    const gap = Math.max(0, Math.min(1, door)) * (w - 6);
    g.fillStyle = "#0a1226";
    g.fillRect(x + w / 2 - gap / 2, y + 2, gap, h - 4);
    g.fillStyle = "#06101f";
    g.font = `bold ${Math.min(12, h - 3)}px system-ui`; g.textAlign = "center";
    if (gap < w - 14) g.fillText(String(ca[2]), x + w / 2, y + h / 2 + 0.5);
    g.textAlign = "left";
    g.fillStyle = "#8fa0bf"; g.font = "10px system-ui"; g.textAlign = "center";
    g.fillText(`C${k}`, x + w / 2, 6); g.textAlign = "left";
  }
}

function roundRect(g, x, y, w, h, r) {
  g.beginPath();
  g.moveTo(x + r, y); g.arcTo(x + w, y, x + w, y + h, r); g.arcTo(x + w, y + h, x, y + h, r);
  g.arcTo(x, y + h, x, y, r); g.arcTo(x, y, x + w, y, r); g.closePath();
}

function drawSpark() {
  const cv = $("spark");
  const W = cv.clientWidth, H = 46, dpr = window.devicePixelRatio || 1;
  cv.width = W * dpr; cv.height = H * dpr;
  const g = cv.getContext("2d");
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.fillStyle = "#0a1020"; g.fillRect(0, 0, W, H);
  const fr = replay.frames;
  g.beginPath(); g.moveTo(0, H);
  fr.forEach((f) => {
    const s = f.wait.reduce((x, y) => x + y, 0);
    g.lineTo((f.t / idx.end) * W, H - 4 - (s / idx.sparkMax) * (H - 10));
  });
  g.lineTo(W, H); g.closePath();
  g.fillStyle = "rgba(124,92,255,.35)"; g.fill();
  g.strokeStyle = "#7c5cff"; g.stroke();
  const x = (tNow / idx.end) * W;
  g.strokeStyle = "#4cc9f0"; g.beginPath(); g.moveTo(x, 0); g.lineTo(x, H); g.stroke();
  g.fillStyle = "#8fa0bf"; g.font = "10px system-ui"; g.fillText(`people waiting over time (peak ${idx.sparkMax})`, 6, 11);
}

function updateInfo() {
  const nCalls = upperBound(idx.callT, tNow);
  const nServed = upperBound(idx.servedT, tNow);
  const nPicked = upperBound(idx.pickedT, tNow);
  const { a } = frameAt(tNow);
  const waiting = a.wait.reduce((x, y) => x + y, 0);
  const riding = a.cars.reduce((x, c) => x + c[2], 0);
  const kpi = (label, value, unit) => `<div class="kpi"><small>${label}</small><strong>${value}</strong>${unit ? `<span>${unit}</span>` : ""}</div>`;
  $("kpis").innerHTML =
    kpi("Calls so far", nCalls) + kpi("Delivered", nServed) + kpi("Waiting now", waiting) +
    kpi("Riding now", riding) +
    kpi("Avg journey", nServed ? f1(idx.journeySum[nServed] / nServed) : "-", "s") +
    kpi("Avg wait", nPicked ? f1(idx.waitSum[nPicked] / nPicked) : "-", "s");
  const feed = [];
  for (let i = nCalls - 1; i >= 0 && feed.length < 7; i--) {
    const cl = replay.calls[i];
    const dir = cl.dst > cl.src ? "up" : "down";
    feed.push(`<li><span class="t">${fmtT(cl.t)}</span><span class="route">Floor ${cl.src} &rarr; ${cl.dst} <small style="color:var(--muted)">${dir}</small></span><span class="car" style="background:${COLORS[cl.car % COLORS.length]}">Car ${cl.car}</span></li>`);
  }
  $("feed").innerHTML = feed.join("") || `<li><span class="route" style="color:var(--muted)">No calls yet</span></li>`;
}

/* ------------------------------------------------------------------ boot */
async function boot() {
  buildQuick();
  wireForm();
  try {
    const data = await api("/api/presets");
    presets = data.presets;
    algorithms = data.algorithms;
    $("preset").innerHTML = presets.map((p) => `<option value="${p.file}">${p.name}</option>`).join("");
    $("algorithm").innerHTML = algorithms.map((a) => `<option value="${a}">${a === "esp32" ? "esp32 (hardware)" : a}</option>`).join("");
    const def = presets.find((p) => p.name === data.default.meta.name) || presets[0];
    $("preset").value = def.file;
    cfg = clone(data.default);
    syncForm();
  } catch (e) { banner("Could not load configuration: " + e.message); }
}
function fitBanner() { document.documentElement.style.setProperty("--topbar-h", document.querySelector(".topbar").offsetHeight + "px"); }
window.addEventListener("resize", fitBanner);
fitBanner();
boot();
