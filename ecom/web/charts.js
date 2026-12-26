// Drawing. Line and bar charts use ECharts; everything that is really a table with marks
// in it (intervals, heat tables, the 1,000 cells) is plain HTML and SVG.

// Make an element: h("p", { class: "quiet" }, "text", child). Text is never parsed as HTML,
// so names from an uploaded file cannot inject anything.
function h(tag, attributes = {}, ...children) {
  const svg = ["svg", "path", "rect", "circle", "g", "title"].includes(tag);
  const element = svg ? document.createElementNS("http://www.w3.org/2000/svg", tag) : document.createElement(tag);
  for (const [name, value] of Object.entries(attributes)) {
    if (value === null || value === undefined || value === false) continue;
    if (name.startsWith("on")) element.addEventListener(name.slice(2), value);
    else if (name === "vars") for (const [key, v] of Object.entries(value)) element.style.setProperty(`--${key}`, v);
    else element.setAttribute(name, value === true ? "" : value);
  }
  element.append(...children.flat(Infinity).filter((child) => child !== null && child !== undefined && child !== false));
  return element;
}

const color = (name) => getComputedStyle(document.documentElement).getPropertyValue(`--${name}`).trim();

// ---- Tooltip for HTML marks -------------------------------------------------------------

const tip = {
  attach(element, text) {
    element.dataset.tip = "";
    element.addEventListener("pointermove", (event) => tip.show(event, text));
    element.addEventListener("pointerleave", () => { document.getElementById("tip").hidden = true; });
    return element;
  },
  show(event, text) {
    const box = document.getElementById("tip");
    box.textContent = text;
    box.hidden = false;
    const x = Math.min(event.clientX + 14, innerWidth - box.offsetWidth - 8);
    const y = event.clientY + 18 + box.offsetHeight > innerHeight ? event.clientY - box.offsetHeight - 12 : event.clientY + 18;
    box.style.transform = `translate(${Math.max(8, x)}px, ${y}px)`;
  },
};

// ---- ECharts ----------------------------------------------------------------------------

const mounted = new Map(); // container -> function that draws it again, for theme changes

function mountChart(container, makeOption) {
  let chart = null;
  const draw = () => {
    chart?.dispose();
    chart = echarts.init(container, null, { renderer: "svg" });
    chart.setOption(makeOption(container.clientWidth));
  };
  const observer = new ResizeObserver(() => {
    if (!container.isConnected) { observer.disconnect(); chart?.dispose(); mounted.delete(container); return; }
    if (!container.clientWidth) return;
    if (!chart) draw(); else if (chart.getWidth() !== container.clientWidth) draw();
  });
  observer.observe(container);
  mounted.set(container, draw);
}

function redrawCharts() {
  for (const [container, draw] of mounted) if (container.isConnected && container.clientWidth) draw();
}

function chartBase(extra) {
  const text = { color: color("ink-2"), fontFamily: getComputedStyle(document.body).fontFamily, fontSize: 12 };
  return {
    animation: !matchMedia("(prefers-reduced-motion: reduce)").matches,
    animationDuration: 300,
    textStyle: text,
    grid: { left: 4, right: 14, top: 16, bottom: 4, containLabel: true },
    aria: { enabled: true, label: { description: extra.description } },
    tooltip: {
      trigger: "axis", confine: true, padding: [7, 10], borderWidth: 1, borderColor: color("line-strong"),
      backgroundColor: color("paper"), extraCssText: "box-shadow:none;border-radius:3px",
      axisPointer: { type: "line", lineStyle: { color: color("ink-2"), width: 1, type: "solid" } },
      formatter: (items) => tooltipRows(extra.tooltip([items].flat())),
    },
  };
}

// rows: { title, lines: [{ value, name, color, dashed }] }
function tooltipRows({ title, lines }) {
  return h("div", { class: "tip-rows" }, h("div", {}, title), lines.map((line) =>
    h("div", { class: line.color ? `key line${line.dashed ? " dashed" : ""}` : "", vars: { color: line.color || "" } },
      h("span", {}, h("b", {}, line.value), line.name))));
}

function axis(kind, extra = {}) {
  const isValue = kind === "value";
  return {
    type: kind,
    axisLine: { show: !isValue || Boolean(extra.name), lineStyle: { color: color("line-strong") } },
    axisTick: { show: false },
    splitLine: { show: false, lineStyle: { color: color("line") } },
    ...extra,
    axisLabel: { color: color("ink-2"), fontSize: 12, ...extra.axisLabel },
  };
}

const nameBelow = (name) => ({ name, nameLocation: "middle", nameGap: 28, nameTextStyle: { color: color("ink-2"), fontSize: 12 } });

function dailyChart({ dates, values, ink, episodes, words, format, formatDate, description }) {
  // Centered, so the line peaks where the bars do.
  const average = values.map((_, i) => (i < 3 || i > values.length - 4 ? null : values.slice(i - 3, i + 4).reduce((a, b) => a + b) / 7));
  return (width) => ({
    ...chartBase({
      description,
      tooltip: (items) => ({
        title: formatDate(dates[items[0].dataIndex], true),
        lines: [{ value: format(values[items[0].dataIndex]), name: words.day, color: `color-mix(in oklab, ${color(ink)} 40%, ${color("paper")})` },
          average[items[0].dataIndex] !== null && { value: format(average[items[0].dataIndex]), name: words.average, color: color(ink) }].filter(Boolean),
      }),
    }),
    grid: { left: 4, right: 14, top: 30, bottom: 4, containLabel: true },
    // Without a tick for every day, ECharts would stretch the gray areas to the next label.
    xAxis: axis("category", { data: dates, axisTick: { show: false, interval: 0 }, axisLabel: { interval: Math.max(0, Math.ceil(dates.length / Math.max(3, width / 110)) - 1), formatter: (d) => formatDate(d) } }),
    yAxis: axis("value", { splitNumber: 4, splitLine: { show: true, lineStyle: { color: color("line") } }, axisLabel: { formatter: (v) => format(v) } }),
    series: [
      {
        type: "bar", data: values, barMaxWidth: 14, barCategoryGap: "28%",
        itemStyle: { color: color(ink), opacity: 0.36, borderRadius: [2, 2, 0, 0] }, emphasis: { itemStyle: { opacity: 0.7 } },
        markArea: {
          silent: true, itemStyle: { color: color("shade") },
          label: { position: "top", distance: 6, color: color("ink"), fontSize: 12, fontFamily: "inherit" },
          data: episodes.map((e) => [{ name: e.label, xAxis: e.start }, { xAxis: e.end }]),
        },
      },
      { type: "line", data: average, showSymbol: false, lineStyle: { width: 2, color: color(ink) }, itemStyle: { color: color(ink) }, z: 3 },
    ],
  });
}

function reachChart({ points, words, format, exact, description }) {
  const last = points.length - 1;
  return () => ({
    ...chartBase({
      description,
      tooltip: (items) => ({ title: words.days(points[items[0].dataIndex].days), lines: [{ value: exact(items[0].value[1]), name: words.series, color: color("ink-2") }] }),
    }),
    grid: { left: 4, right: 40, top: 24, bottom: 28, containLabel: true },
    xAxis: axis("value", { min: 0, max: points[last].days, ...nameBelow(words.axis) }),
    yAxis: axis("value", { min: 0, splitNumber: 3, splitLine: { show: true, lineStyle: { color: color("line") } }, axisLabel: { formatter: format } }),
    series: [{
      type: "line", data: points.map((p) => [p.days, p.rate]), symbol: "circle", symbolSize: 9, showAllSymbol: true, clip: false,
      lineStyle: { width: 2, color: color("ink-2") }, itemStyle: { color: color("ink-2"), borderColor: color("paper"), borderWidth: 2 },
      label: { show: true, color: color("ink"), fontSize: 13, fontWeight: 600, fontFamily: "inherit", distance: 8, formatter: (p) => (p.dataIndex === last ? words.label : "") },
    }],
  });
}

function retentionChart({ curve, words, format, exact, description }) {
  const at = (key) => curve.map((row) => row[key]);
  return () => ({
    ...chartBase({
      description,
      tooltip: (items) => {
        const row = curve[items[0].dataIndex];
        return { title: words.day(row.age), lines: [{ value: exact(row.rate), name: words.rate, color: color("view") }, { value: `${exact(row.low)}–${exact(row.high)}`, name: words.interval }] };
      },
    }),
    xAxis: axis("category", { data: at("age"), boundaryGap: false, axisLabel: { interval: (i) => curve[i].age === 1 || curve[i].age % 7 === 0, formatter: (n) => words.day(n) } }),
    yAxis: axis("value", { min: 0, splitNumber: 4, splitLine: { show: true, lineStyle: { color: color("line") } }, axisLabel: { formatter: format } }),
    series: [
      { type: "line", data: at("low"), stack: "band", symbol: "none", lineStyle: { opacity: 0 }, silent: true },
      { type: "line", data: curve.map((r) => r.high - r.low), stack: "band", symbol: "none", lineStyle: { opacity: 0 }, areaStyle: { color: color("view"), opacity: 0.14 }, silent: true },
      { type: "line", data: at("rate"), symbol: "circle", symbolSize: 8, showSymbol: false, lineStyle: { width: 2, color: color("view") }, itemStyle: { color: color("view"), borderColor: color("paper"), borderWidth: 2 } },
    ],
  });
}

function gainChart({ model, rule, words, format, exact, description }) {
  const share = (i, series) => i / (series.length - 1);
  const line = (series, ink, extra = {}) => ({
    type: "line", data: series.map((y, i) => [share(i, series), y]), symbol: "circle", symbolSize: 8, showSymbol: false,
    lineStyle: { width: 2, color: ink }, itemStyle: { color: ink, borderColor: color("paper"), borderWidth: 2 }, ...extra,
  });
  return () => ({
    ...chartBase({
      description,
      tooltip: (items) => {
        const i = items[0].dataIndex;
        return {
          title: `${words.contacted} ${format(share(i, model))}`,
          lines: [{ value: exact(model[i]), name: words.model, color: color("deal") }, { value: exact(rule[i]), name: words.rule, color: color("ink-2") },
            { value: format(share(i, model)), name: words.random, color: color("line-strong"), dashed: true }],
        };
      },
    }),
    grid: { left: 4, right: 14, top: 12, bottom: 28, containLabel: true },
    xAxis: axis("value", { min: 0, max: 1, splitNumber: 5, axisLabel: { formatter: format }, ...nameBelow(words.contacted) }),
    yAxis: axis("value", { min: 0, max: 1, splitNumber: 5, splitLine: { show: true, lineStyle: { color: color("line") } }, axisLabel: { formatter: format } }),
    series: [
      line(model.map((_, i) => share(i, model)), color("line-strong"), { lineStyle: { width: 1.5, type: [6, 4], color: color("line-strong") }, silent: true }),
      line(rule, color("ink-2")),
      line(model, color("deal"), {
        z: 4,
        markPoint: { symbol: "circle", symbolSize: 9, silent: true, itemStyle: { color: color("deal"), borderColor: color("paper"), borderWidth: 2 },
          label: { position: "left", distance: 8, color: color("ink"), fontSize: 13, fontWeight: 600, fontFamily: "inherit", formatter: () => words.label },
          data: [{ coord: [0.1, model[2]] }] },
      }),
    ],
  });
}

// ---- Marks made of HTML and SVG -----------------------------------------------------------

// 1,000 cells, purchases first. Each group is one path, so this stays light.
// `fresh` lets the colored cells appear one group after the other.
function unitGrid({ deal, intent, view }, columns, label, names, fresh) {
  const step = 10, size = 8, rows = Math.ceil(1000 / columns);
  const cells = (from, count) => Array.from({ length: count }, (_, i) => {
    const n = from + i;
    return `M${(n % columns) * step} ${Math.floor(n / columns) * step}h${size}v${size}h-${size}z`;
  }).join("");
  const group = (kind, from, count, ink) =>
    tip.attach(h("path", { class: kind, d: cells(from, count), vars: {}, fill: `var(--${ink})` }), `${names[kind]} ${count}`);
  return h("svg", { class: `units${fresh ? " fresh" : ""}`, viewBox: `0 0 ${columns * step - (step - size)} ${rows * step - (step - size)}`, role: "img", "aria-label": label },
    group("deal", 0, deal, "deal"), group("intent", deal, intent, "intent"), group("view", deal + intent, view, "view-pale"));
}

const meter = (share, text, ink) => h("div", { class: "meter", vars: { share, ...(ink && { color: `var(--${ink})` }) } }, h("i"), h("span", {}, text));

// A dot with its interval on a shared scale from 0 to max.
function rangeMark({ value, low, high, max, overall, ink }) {
  const at = (v) => `${Math.min(100, (v / max) * 100)}%`;
  return h("div", { class: overall === null ? "range" : "range compared", vars: { at: at(value), low: at(low), high: at(high), ...(overall !== null && { overall: at(overall) }), color: `var(--${ink})` } },
    h("i"), h("b"));
}

function rangeScale(max, format) {
  const step = [0.001, 0.002, 0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.25, 0.5].find((s) => max / s <= 4.01) || 1;
  const ticks = Array.from({ length: Math.floor(max / step + 1e-9) + 1 }, (_, i) => i * step);
  return h("span", { class: "scale" }, ticks.map((tick) => {
    const mark = h("span", {}, format(tick));
    mark.style.left = `${(tick / max) * 100}%`;
    return mark;
  }));
}

// Round up to a scale end that divides into even steps.
function niceMax(value) {
  const steps = [0.005, 0.01, 0.02, 0.04, 0.05, 0.06, 0.08, 0.1, 0.15, 0.2, 0.3, 0.4, 0.5, 0.6, 0.8, 1];
  return steps.find((s) => value <= s) || 1;
}
