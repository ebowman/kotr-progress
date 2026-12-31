"use strict";

// All text from the JSON goes in through textContent or setAttribute: ride
// names are free text.

const SVG_NS = document.getElementById("svg-ns").namespaceURI;
const DAY_MS = 86400000;
const ROLLING_GAP_DAYS = 14;
// Data files without page.cadence_rolling_days were all built with this window.
const LEGACY_CADENCE_DAYS = 28;
const NUMBER_WORDS = ["zero", "one", "two", "three", "four", "five", "six",
  "seven", "eight", "nine", "ten", "eleven", "twelve"];

// The days-to-event range of the data, set by render.
let xMin = 0;
let xMax = 0;

function el(tag, attrs, ...children) {
  return fill(document.createElement(tag), attrs, children);
}

function svg(tag, attrs, ...children) {
  return fill(document.createElementNS(SVG_NS, tag), attrs, children);
}

function fill(node, attrs, children) {
  for (const [name, value] of Object.entries(attrs || {})) node.setAttribute(name, value);
  for (const child of children) {
    if (child === null || child === undefined) continue;
    node.append(typeof child === "object" ? child : document.createTextNode(String(child)));
  }
  return node;
}

const isNumber = (value) => typeof value === "number" && Number.isFinite(value);

function format(value, decimals = 0) {
  return value.toLocaleString("en-GB", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
}

const dayNumber = (iso) => Math.round(Date.parse(iso + "T00:00:00Z") / DAY_MS);

function niceDate(iso) {
  return new Date(dayNumber(iso) * DAY_MS).toLocaleDateString("en-GB", {
    day: "numeric", month: "short", year: "numeric", timeZone: "UTC",
  });
}

const isDays = (value) => Number.isInteger(value) && value > 0;

// A length of time as words: whole weeks as weeks, anything else as days.
function duration(days, spelled) {
  const weeks = days % 7 === 0;
  const count = weeks ? days / 7 : days;
  const amount = spelled ? NUMBER_WORDS[count] || count : count;
  return `${amount} ${weeks ? "week" : "day"}${count === 1 ? "" : "s"}`;
}

const list = (value) => (Array.isArray(value) ? value : []);
const rowsOf = (season) => list(season && season.rows);
const lastOf = (items) => (items.length ? items[items.length - 1] : null);

// A trailing window: its length in days and the suffix of its fields. Without a
// declared length (older files), both come from the keys in the data.
function rollingWindow(declared, rows, prefix) {
  const pattern = new RegExp(`^${prefix}_(\\d+)d$`);
  const found = rows.flatMap((row) => Object.keys(row))
    .map((key) => pattern.exec(key)).filter(Boolean).map((match) => Number(match[1]));
  const days = isDays(declared) ? declared : found[0];
  return { days, suffix: `${found.includes(days) || !found.length ? days : found[0]}d` };
}

// The notes from the data that belong to one panel; other ids are ignored.
function withNotes(panel, notes, id) {
  panel.append(...list(notes)
    .filter((n) => n && n.panel === id && typeof n.text === "string" && n.text)
    .map((n) => el("p", { class: "note" }, n.text)));
  return panel;
}

// ---------------------------------------------------------------- charts

function niceTicks(low, high, count) {
  const raw = (high - low) / count;
  const power = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * power).find((s) => s >= raw);
  const ticks = [];
  for (let i = Math.floor(low / step); i <= Math.ceil(high / step); i += 1) ticks.push(i * step);
  return { ticks, step };
}

function decimalsFor(step) {
  let decimals = 0;
  while (decimals < 4 && Math.abs(step * 10 ** decimals - Math.round(step * 10 ** decimals)) > 1e-6) {
    decimals += 1;
  }
  return decimals;
}

// A frame with gridlines, ticks and scales.
function frame(width, height, { xDomain, yValues, fromZero, xTicks, xName, yName, top = 12, label }) {
  let low = fromZero ? 0 : Math.min(...yValues);
  let high = Math.max(...yValues);
  if (!(high > low)) {
    low -= fromZero ? 0 : 1;
    high = low + 2;
  }
  const { ticks, step } = niceTicks(low, high, 4);
  const yMin = ticks[0];
  const yMax = ticks[ticks.length - 1];
  const decimals = decimalsFor(step);
  const left = 12 + 7 * Math.max(...ticks.map((t) => format(t, decimals).length));
  const box = { left, right: width - 14, top, bottom: height - 36 };
  const x = (v) => box.left + ((v - xDomain[0]) / (xDomain[1] - xDomain[0])) * (box.right - box.left);
  const y = (v) => box.bottom - ((v - yMin) / (yMax - yMin)) * (box.bottom - box.top);
  const node = svg("svg", {
    class: "chart", viewBox: `0 0 ${width} ${height}`, role: "img", "aria-label": label,
  });
  for (const tick of ticks) {
    node.append(
      svg("line", { class: "gridline", x1: box.left, x2: box.right, y1: y(tick), y2: y(tick) }),
      svg("text", { x: box.left - 6, y: y(tick) + 4, "text-anchor": "end" }, format(tick, decimals)),
    );
  }
  for (const [value, text] of xTicks) {
    node.append(svg("text", { x: x(value), y: box.bottom + 16, "text-anchor": "middle" }, text));
  }
  node.append(svg("text", { x: box.right, y: height - 4, "text-anchor": "end" }, xName));
  if (yName) node.append(svg("text", { x: 0, y: 11 }, yName));
  return { node, x, y, box };
}

// Null values end a segment, so missing stretches show as gaps.
function segments(points, maxGap) {
  const result = [];
  let current = [];
  for (const [px, py] of points) {
    const previous = lastOf(current);
    if (py === null || (maxGap && previous && px - previous[0] > maxGap)) {
      if (current.length) result.push(current);
      current = [];
    }
    if (py !== null) current.push([px, py]);
  }
  if (current.length) result.push(current);
  return result;
}

function drawLine(chart, series, maxGap) {
  for (const segment of segments(series.points, maxGap)) {
    if (segment.length === 1) {
      const [px, py] = segment[0];
      chart.node.append(svg("circle", { class: `dot ${series.cls}`, cx: chart.x(px), cy: chart.y(py), r: 2.5 }));
      continue;
    }
    const d = segment
      .map(([px, py], i) => `${i ? "L" : "M"}${chart.x(px).toFixed(1)} ${chart.y(py).toFixed(1)}`)
      .join("");
    chart.node.append(svg("path", { class: `line ${series.cls}`, d }));
  }
}

function dayTicks(width) {
  const step = width < 420 ? 60 : 30;
  const ticks = [];
  for (let day = -step; day >= xMin; day -= step) ticks.unshift([day, String(day)]);
  ticks.push([0, "event"]);
  return ticks;
}

// Line chart over days to event. Draws this season last so it sits on top.
function timeChart(width, { series, label, fromZero, today, dots = [], maxGap, height, yName }) {
  const values = [...series.flatMap((s) => s.points.map((p) => p[1])), ...dots.map((d) => d.y)]
    .filter(isNumber);
  if (!values.length) return el("p", { class: "note" }, "No data yet.");
  const chart = frame(width, height || Math.round(Math.min(280, Math.max(200, width * 0.55))), {
    xDomain: [xMin, xMax], yValues: values, fromZero, xTicks: dayTicks(width),
    xName: "days to event", label, yName, top: yName ? 24 : 12,
  });
  if (isNumber(today)) {
    const px = chart.x(today);
    const flip = px > width - 60;
    chart.node.append(
      svg("line", { class: "marker", x1: px, x2: px, y1: chart.box.top, y2: chart.box.bottom }),
      svg("text", { x: px + (flip ? -4 : 4), y: chart.box.top + 8, "text-anchor": flip ? "end" : "start" }, "today"),
    );
  }
  for (const dot of dots) {
    chart.node.append(svg("circle", { class: "ride", cx: chart.x(dot.x), cy: chart.y(dot.y), r: 3.5 },
      svg("title", {}, dot.title)));
  }
  for (const s of [...series].reverse()) drawLine(chart, s, maxGap);
  return chart.node;
}

// Monotone cubic curve through the points: smooth, and never below zero.
function smoothPath(points) {
  const slopes = points.slice(1).map((p, i) => (p[1] - points[i][1]) / (p[0] - points[i][0]));
  const tangents = points.map((_, i) => {
    const a = slopes[i - 1];
    const b = slopes[i];
    if (a === undefined) return b;
    if (b === undefined) return a;
    return a * b <= 0 ? 0 : (2 * a * b) / (a + b);
  });
  let d = `M${points[0][0].toFixed(1)} ${points[0][1].toFixed(1)}`;
  for (let i = 1; i < points.length; i += 1) {
    const [x0, y0] = points[i - 1];
    const [x1, y1] = points[i];
    const third = (x1 - x0) / 3;
    d += `C${(x0 + third).toFixed(1)} ${(y0 + tangents[i - 1] * third).toFixed(1)} `
      + `${(x1 - third).toFixed(1)} ${(y1 - tangents[i] * third).toFixed(1)} `
      + `${x1.toFixed(1)} ${y1.toFixed(1)}`;
  }
  return d;
}

function densityChart(width, seasons, label) {
  const curves = seasons
    .map((s) => {
      const cadence = s.cadence || {};
      const total = cadence.total_seconds;
      const bins = list(cadence.bins);
      // Bins are equally wide and in order; each point sits mid-bin.
      const binWidth = bins.length > 1 ? bins[1].rpm - bins[0].rpm : 0;
      return {
        ...s,
        median: cadence.median_rpm,
        low: binWidth ? bins[0].rpm : 0,
        high: binWidth ? bins[bins.length - 1].rpm + binWidth : 0,
        points: total > 0 ? bins.map((b) => [b.rpm + binWidth / 2, (100 * b.seconds) / total]) : [],
      };
    })
    .filter((c) => c.points.length > 1);
  if (!curves.length) return null;
  const shares = curves.flatMap((c) => c.points.map((p) => p[1]));
  // The median labels sit in rows above the plot, clear of its gridlines.
  const top = 12 + 16 * curves.length;
  const low = Math.min(...curves.map((c) => c.low));
  const high = Math.max(...curves.map((c) => c.high));
  const { ticks, step } = niceTicks(low, high, 5);
  const chart = frame(width, Math.round(Math.min(300, Math.max(220, width * 0.4))), {
    xDomain: [low, high],
    yValues: shares,
    top,
    fromZero: true,
    xTicks: ticks.filter((v) => v >= low && v <= high).map((v) => [v, format(v, decimalsFor(step))]),
    xName: "cadence, rpm (share of pedalling time, %)",
    label,
  });
  for (const curve of [...curves].reverse()) {
    chart.node.append(svg("path", {
      class: `line ${curve.cls}`,
      d: smoothPath(curve.points.map(([px, py]) => [chart.x(px), chart.y(py)])),
    }));
  }
  curves.forEach((curve, i) => {
    if (!isNumber(curve.median)) return;
    const px = chart.x(curve.median);
    chart.node.append(
      svg("line", { class: `marker median ${curve.cls}`, x1: px, x2: px, y1: chart.box.top, y2: chart.box.bottom }),
      // Labels sit on separate rows so close medians stay readable.
      svg("text", { class: "label", x: chart.box.left, y: 11 + 16 * i },
        `${curve.season.label} median ${format(curve.median, 1)} rpm`),
    );
  });
  return chart.node;
}

// ---------------------------------------------------------------- panels

function legend(seasons) {
  return el("div", { class: "legend" }, ...seasons.map((s) =>
    el("span", {}, el("i", { class: s.cls }), `${s.season.label} (${s.cls === "now" ? "this season" : "last season"})`)));
}

// A panel whose chart is redrawn to the panel's width, so text stays legible.
function chartPanel(redraws, title, note, seasons, draw) {
  const holder = el("div");
  const panel = el("section", { class: "panel" },
    el("h2", {}, title), note ? el("p", { class: "note" }, note) : null, legend(seasons), holder);
  redraws.push(() => {
    const width = Math.max(260, Math.round(holder.clientWidth) || 600);
    const drawn = draw(width);
    holder.replaceChildren(...[].concat(drawn).filter(Boolean));
  });
  return panel;
}

const METRICS = [
  { id: "distance", title: "Distance", key: "cum_km", total: "km", unit: "km", scale: 1 },
  { id: "hours", title: "Hours", key: "cum_minutes", total: "minutes", unit: "hours", scale: 1 / 60 },
  { id: "energy", title: "Energy", key: "cum_kj", total: "kj", unit: "kJ", scale: 1 },
  { id: "climbing", title: "Climbing", key: "cum_climb_m", total: "climb_m", unit: "m", scale: 1 },
  { title: "Rides", key: null, total: "sessions", unit: "rides", scale: 1 },
];

function comparison(now, before, unit) {
  const difference = Math.round(now) - Math.round(before);
  if (!difference) return "level with last year at this point";
  const amount = `${format(Math.abs(difference))} ${unit}`;
  return `${amount} ${difference > 0 ? "ahead of" : "behind"} last year at this point`;
}

// Last season's rows up to the same number of days before its event.
function atSamePoint(previous, day) {
  return rowsOf(previous).filter((row) => row.days_to_event <= day);
}

function headline(current, previous, today) {
  const latest = lastOf(rowsOf(current));
  const earlier = atSamePoint(previous, today);
  const match = lastOf(earlier);
  const comparable = match && match.days_to_event === today;
  return METRICS.map((metric) => {
    let now = 0;
    let before = null;
    if (metric.key) {
      if (latest) now = latest[metric.key] * metric.scale;
      if (comparable) before = match[metric.key] * metric.scale;
    } else {
      now = (current.totals && current.totals.sessions) || 0;
      if (comparable) before = earlier.reduce((sum, row) => sum + row.sessions, 0);
    }
    const words = before === null
      ? "no figure from last year for this point"
      : comparison(now, before, metric.unit);
    return { ...metric, now, text: `${format(Math.round(now))} ${metric.unit}`, words };
  });
}

function cumulativePanel(redraws, seasons, metric, figure, today) {
  const series = seasons.map((s) => ({
    cls: s.cls,
    points: rowsOf(s.season).map((r) => [r.days_to_event, isNumber(r[metric.key]) ? r[metric.key] * metric.scale : null]),
  }));
  const label = `Cumulative ${metric.title.toLowerCase()} by days to event. `
    + `This season ${figure.text}, ${figure.words}.`;
  const unit = { km: " (km)", kJ: " (kJ)", m: " (m)" }[metric.unit] || "";
  return chartPanel(redraws, `${metric.title}, cumulative${unit}`, null, seasons, (width) => timeChart(width, { series, label, fromZero: true, today }));
}

function seriesOf(seasons, key) {
  return seasons.map((s) => ({
    cls: s.cls,
    points: rowsOf(s.season).map((r) => [r.days_to_event, isNumber(r[key]) ? r[key] : null]),
  }));
}

function latestWords(seasons, key, today, decimals, unit) {
  return seasons.map((s) => {
    const rows = rowsOf(s.season).filter((r) => r.days_to_event <= today && isNumber(r[key]));
    const row = lastOf(rows);
    const value = row ? `${format(row[key], decimals)}${unit}` : "no figure";
    return `${s.season.label}: ${value}`;
  }).join(", ");
}

function trendPanel(redraws, seasons, today, { title, note, key, decimals, unit, fromZero, dots }) {
  const series = seriesOf(seasons, key);
  const label = `${title}. Latest at this point, ${latestWords(seasons, key, today, decimals, unit)}.`;
  return chartPanel(redraws, title, note, seasons, (width) =>
    timeChart(width, { series, label, fromZero, today, dots }));
}

function efDots(season) {
  const event = dayNumber(season.event_date);
  return list(season.ef_rides).filter((r) => isNumber(r.ef)).map((ride) => ({
    x: dayNumber(ride.date) - event,
    y: ride.ef,
    title: `${niceDate(ride.date)}: ${format(ride.ef, 2)}${ride.name ? ` · ${ride.name}` : ""}`,
  }));
}

function cadencePanel(redraws, seasons, today, days) {
  // Last season is compared up to the same point when the data has that.
  const shown = seasons.map((s) => {
    const samePoint = s.cls === "before" ? s.season.cadence_same_point : null;
    return { ...s, samePoint: Boolean(samePoint), cadence: samePoint || s.season.cadence };
  });
  const has = (s) => s.cadence && s.cadence.total_seconds > 0;
  const words = shown.map((s) => has(s)
    ? `${s.season.label}${s.samePoint ? " (up to the same point)" : ""} median ${format(s.cadence.median_rpm, 1)} rpm`
    : `${s.season.label} no cadence data`).join(", ");
  const missing = shown.filter((s) => !has(s))
    .map((s) => el("p", { class: "note" }, `${s.season.label}: no cadence data.`));
  const trend = seasons.map((s) => {
    const event = dayNumber(s.season.event_date);
    return {
      cls: s.cls,
      points: list(s.season.cadence && s.season.cadence.rolling)
        .map((p) => [dayNumber(p.date) - event, p.median_rpm]),
    };
  });
  const latest = seasons.map((s, i) => {
    const point = lastOf(trend[i].points.filter(([day, value]) => day <= today && isNumber(value)));
    return `${s.season.label}: ${point ? `${format(point[1], 1)} rpm` : "no figure"}`;
  }).join(", ");
  const before = shown.find((s) => s.cls === "before" && has(s));
  const compared = !before ? ""
    : `: this season so far against ${before.samePoint ? "last season up to the same point" : "the whole of last season"}`;
  return chartPanel(redraws, "Cadence",
    `Share of pedalling time at each cadence${compared}. Then the ${days}-day median over time.`, seasons, (width) => {
      const density = densityChart(width, shown, `Cadence distribution. ${words}.`);
      if (!density) return el("p", { class: "note" }, "No cadence data.");
      return [
        ...missing,
        density,
        timeChart(width, {
          series: trend, label: `${days}-day median cadence by days to event. Latest at this point, ${latest}.`,
          fromZero: false, today, maxGap: ROLLING_GAP_DAYS, height: 180, yName: "rpm",
        }),
      ];
    });
}

const rollingOf = (season) => list(season.power_bests && season.power_bests.rolling);

function powerSeries(seasons, key) {
  return seasons.map((s) => ({
    cls: s.cls,
    points: rollingOf(s.season).map((r) => [r.days_to_event, isNumber(r[key]) ? r[key] : null]),
  }));
}

// The figure of the latest day up to this point, which may be none.
function powerWords(seasons, key, today) {
  return seasons.map((s) => {
    const row = lastOf(rollingOf(s.season).filter((r) => r.days_to_event <= today));
    const value = row && isNumber(row[key]) ? `${format(row[key])} W` : "no figure";
    return `${s.season.label}: ${value}`;
  }).join(", ");
}

function powerDots(season) {
  const event = dayNumber(season.event_date);
  return list(season.power_bests && season.power_bests.rides)
    .filter((r) => isNumber(r.best_20min))
    .map((ride) => ({
      x: dayNumber(ride.date) - event,
      y: ride.best_20min,
      title: `${niceDate(ride.date)}: ${format(ride.best_20min)} W for 20 minutes`,
    }));
}

function powerPanel(redraws, seasons, today, declaredDays) {
  const { days, suffix } = rollingWindow(
    declaredDays, seasons.flatMap((s) => rollingOf(s.season)), "best_20min");
  const trailing = days ? ` (trailing ${duration(days)})` : "";
  const powerTitle = `Best 20-minute power${trailing}`;
  const keys = [`best_5min_${suffix}`, `best_20min_${suffix}`, `best_60min_${suffix}`];
  const [key5, key20, key60] = keys;
  const hasPower = seasons.some((s) => rollingOf(s.season).some((r) => keys.some((k) => isNumber(r[k]))));
  if (!hasPower) {
    return el("section", { class: "panel" }, el("h2", {}, powerTitle),
      el("p", { class: "note" }, "No power data available."));
  }
  const chart = (width, key, title, extra) => timeChart(width, {
    series: powerSeries(seasons, key),
    label: `${title}. Latest at this point, ${powerWords(seasons, key, today)}.`,
    fromZero: false, today, yName: "W", ...extra,
  });
  const within = days ? ` in the previous ${duration(days, true)}` : "";
  const panel = chartPanel(redraws, powerTitle,
    `The highest 20-minute average you actually held${within}; `
      + "it rises with hard efforts and fades without them. Dots are this season's rides.",
    seasons, (width) => chart(width, key20, powerTitle, { dots: powerDots(seasons[0].season) }));
  const small = [[key5, "5-minute"], [key60, "60-minute"]].map(([key, name]) => {
    const title = `Best ${name} power${trailing}`;
    const holder = el("div");
    redraws.push(() => {
      const width = Math.max(260, Math.round(holder.clientWidth) || 400);
      holder.replaceChildren(chart(width, key, title, { height: 200 }));
    });
    return el("div", {}, el("h3", {}, title), holder);
  });
  panel.append(el("div", { class: "pair" }, ...small));
  return panel;
}

// Best figure up to the same point, with the first date it was reached.
function best(season, key, today) {
  const rows = rowsOf(season).filter((r) => r.days_to_event <= today);
  const row = lastOf(rows);
  if (!row || !(row[key] > 0)) return null;
  return { value: row[key], date: rows.find((r) => r[key] === row[key]).date };
}

function bestTiles(seasons, today) {
  const kinds = [
    { title: "Longest ride so far", key: "longest_ride_km_so_far", unit: "km", decimals: 1 },
    { title: "Biggest climbing day so far", key: "biggest_climb_day_m_so_far", unit: "m", decimals: 0 },
  ];
  const tiles = [];
  for (const kind of kinds) {
    for (const s of seasons) {
      const found = best(s.season, kind.key, today);
      const ride = s.season.longest_ride;
      const name = found && kind.unit === "km" && ride && ride.date === found.date ? ride.name : null;
      const whole = kind.unit === "km" ? ride && ride.km
        : s.season.biggest_climb_day && s.season.biggest_climb_day.climb_m;
      tiles.push(el("div", { class: "tile" },
        el("h2", {}, kind.title),
        el("p", { class: "note" }, s.cls === "now" ? s.season.label : `${s.season.label}, at the same point`),
        el("p", { class: "value" }, found ? `${format(found.value, kind.decimals)} ${kind.unit}` : "none yet"),
        found ? el("p", { class: "note" }, niceDate(found.date)) : null,
        name ? el("p", { class: "note" }, name) : null,
        s.cls === "before" && isNumber(whole)
          ? el("p", { class: "note" }, `Whole season: ${format(whole, kind.decimals)} ${kind.unit}`)
          : null,
      ));
    }
  }
  return el("div", { class: "tiles" }, ...tiles);
}

function heatPanel(season, generated) {
  const byDate = new Map(rowsOf(season).map((r) => [r.date, r]));
  const first = dayNumber(season.first_date);
  const end = dayNumber(season.event_date) + xMax;
  const weekday = (n) => (new Date(n * DAY_MS).getUTCDay() + 6) % 7; // Monday is 0
  const start = first - weekday(first);
  const size = 13;
  const step = 16;
  const left = 30;
  const top = 18;
  const width = left + step * (Math.floor((end - start) / 7) + 1);
  const height = top + step * 7;
  const ridden = rowsOf(season).filter((r) => r.minutes > 0);
  const minutes = ridden.reduce((sum, r) => sum + r.minutes, 0);
  const node = svg("svg", {
    class: "heat", width, height, viewBox: `0 0 ${width} ${height}`, role: "img",
    "aria-label": `Riding calendar for ${season.label}: rode on ${ridden.length} of ${byDate.size} days, `
      + `${format(Math.round(minutes / 60))} hours.`,
  });
  [[0, "Mon"], [2, "Wed"], [4, "Fri"], [6, "Sun"]].forEach(([row, text]) =>
    node.append(svg("text", { x: 0, y: top + row * step + 11 }, text)));
  let month = "";
  let labelled = -3;
  for (let n = first; n <= end; n += 1) {
    const iso = new Date(n * DAY_MS).toISOString().slice(0, 10);
    const week = Math.floor((n - start) / 7);
    if (iso.slice(0, 7) !== month) {
      month = iso.slice(0, 7);
      if (week - labelled >= 3) {
        labelled = week;
        const name = new Date(n * DAY_MS).toLocaleDateString("en-GB", { month: "short", timeZone: "UTC" });
        node.append(svg("text", { x: left + week * step, y: 11 }, name));
      }
    }
    const row = byDate.get(iso);
    const value = row ? row.minutes : 0;
    const level = value <= 0 ? 0 : value < 45 ? 1 : value < 90 ? 2 : value < 150 ? 3 : 4;
    const future = n > dayNumber(generated);
    node.append(svg("rect", {
      class: future ? "future" : `h${level}`,
      x: left + week * step, y: top + weekday(n) * step, width: size, height: size, rx: 2,
    }, svg("title", {}, future ? niceDate(iso) : `${niceDate(iso)}: ${format(value)} minutes`)));
  }
  const key = ["none", "under 45 min", "45–89", "90–149", "150 min or more"].map((text, level) =>
    el("span", {}, el("i", { class: `swatch h${level}` }), text));
  // The calendar keeps its size and scrolls sideways on narrow screens.
  return el("section", { class: "panel heat" },
    el("h2", {}, "Consistency this season"),
    el("div", { class: "legend" }, ...key),
    el("div", { class: "heat-scroll" }, node));
}

// ---------------------------------------------------------------- page

function webLink(url, text, attrs) {
  if (typeof url !== "string" || !url) return null;
  try {
    if (!/^https?:$/.test(new URL(url, window.location.href).protocol)) return null;
  } catch {
    return null;
  }
  return el("a", { href: url, rel: "noopener", ...attrs }, text);
}

function check(data) {
  const isDate = (v) => typeof v === "string" && Number.isFinite(dayNumber(v));
  const current = data && list(data.seasons)[0];
  if (!current || !data.page || !isDate(data.generated_date) || !isDate(current.event_date)
      || !isDate(current.first_date) || !Array.isArray(current.rows)) {
    throw new Error("unexpected data layout");
  }
}

function render(data) {
  check(data);
  const [current, previous] = data.seasons;
  const seasons = [{ season: current, cls: "now" }];
  if (previous && rowsOf(previous).length) seasons.push({ season: previous, cls: "before" });
  const page = data.page;
  // Days to event covered by the data: from the earliest window start or row to
  // the latest row, and never short of the event itself.
  const covered = seasons.flatMap(({ season }) => [
    dayNumber(season.first_date) - dayNumber(season.event_date),
    ...rowsOf(season).map((r) => r.days_to_event),
  ]).filter(isNumber);
  xMin = Math.min(...covered);
  xMax = Math.max(0, ...covered);
  const efWindow = rollingWindow(
    page.ef_rolling_days, seasons.flatMap((s) => rowsOf(s.season)), "ef_rolling");
  const efAverages = efWindow.days ? `${efWindow.days}-day` : "rolling";
  const cadenceDays = isDays(page.cadence_rolling_days) ? page.cadence_rolling_days : LEGACY_CADENCE_DAYS;
  const toGo = dayNumber(current.event_date) - dayNumber(data.generated_date);
  const latest = lastOf(rowsOf(current));
  const today = latest ? latest.days_to_event : Math.max(xMin, Math.min(xMax, -toGo));

  document.title = page.title || document.title;
  document.getElementById("sample-banner").hidden = page.sample !== true;
  const countdown = toGo > 0 ? `${format(toGo)} ${toGo === 1 ? "day" : "days"} to go`
    : toGo >= -xMax ? "Event under way" : "Event complete";
  document.getElementById("header").replaceChildren(...[
    el("div", {},
      el("h1", {}, page.title),
      el("p", { class: "subtitle" }, page.subtitle),
      el("p", { class: "countdown" }, countdown)),
    webLink(page.fundraising_url, "Support the fundraiser", { class: "button" }),
  ].filter(Boolean));

  const redraws = [];
  const figures = headline(current, previous, today);
  const grid = (...panels) => el("div", { class: "grid" }, ...panels);
  const main = document.getElementById("main");
  main.replaceChildren(
    el("div", { class: "tiles" }, ...figures.map((f) => el("div", { class: "tile" },
      el("h2", {}, f.title), el("p", { class: "value" }, f.text), el("p", { class: "note" }, f.words)))),
    grid(...METRICS.map((metric, i) => metric.key
      && withNotes(cumulativePanel(redraws, seasons, metric, figures[i], today), page.notes, metric.id))
      .filter(Boolean)),
    grid(
      withNotes(trendPanel(redraws, seasons, today, {
        title: "Efficiency factor",
        note: "Power per heartbeat on steady endurance rides; higher is fitter. "
          + `Dots are this season's rides, lines are ${efAverages} averages.`,
        key: `ef_rolling_${efWindow.suffix}`, decimals: 2, unit: "", fromZero: false, dots: efDots(current),
      }), page.notes, "efficiency"),
      withNotes(trendPanel(redraws, seasons, today, {
        title: "Fitness", note: "Intervals.icu fitness: the longer-term average of training load.",
        key: "fitness", decimals: 0, unit: "", fromZero: true,
      }), page.notes, "fitness"),
    ),
    withNotes(powerPanel(redraws, seasons, today, page.power_rolling_days), page.notes, "power"),
    withNotes(cadencePanel(redraws, seasons, today, cadenceDays), page.notes, "cadence"),
    bestTiles(seasons, today),
    withNotes(heatPanel(current, data.generated_date), page.notes, "calendar"),
  );

  document.getElementById("footer").replaceChildren(...[
    el("span", {}, "Source: Intervals.icu"),
    ...list(data.credits).map((credit) => el("span", {}, credit)),
    el("span", {}, `Updated ${niceDate(data.generated_date)}`),
    webLink(page.repo_url, "Code on GitHub"),
  ].filter(Boolean));

  document.getElementById("page").hidden = false;
  document.getElementById("message").hidden = true;

  const redraw = () => redraws.forEach((draw) => draw());
  redraw();
  let drawnWidth = window.innerWidth;
  let timer = 0;
  window.addEventListener("resize", () => {
    clearTimeout(timer);
    timer = setTimeout(() => {
      if (window.innerWidth !== drawnWidth) {
        drawnWidth = window.innerWidth;
        redraw();
      }
    }, 150);
  });
}

async function main() {
  try {
    const response = await fetch("data/progress.json", { cache: "no-cache" });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    render(await response.json());
  } catch (error) {
    console.error(error);
    document.getElementById("page").hidden = true;
    const message = document.getElementById("message");
    message.hidden = false;
    message.textContent = "Sorry, the training data could not be loaded. Please try again later.";
  }
}

main();
