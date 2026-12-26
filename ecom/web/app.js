// The page: which data is shown, in which language, and how each section is built.

const payload = JSON.parse(document.getElementById("payload").textContent);
const page = document.getElementById("page");
const params = new URLSearchParams(location.search);

const state = {
  lang: ["zh", "en"].includes(params.get("lang")) ? params.get("lang") : navigator.language.toLowerCase().startsWith("zh") ? "zh" : "en",
  datasets: [], // { id, name, first_day, last_day, categories }
  dataset: null, // id
  range: "all", start: "", end: "", category: "",
  result: null,
  message: null, // { zh, en } shown above the results
  showAllFindings: false,
};

// ---- Words and numbers ------------------------------------------------------------------

const words = () => TEXT[state.lang];
const fill = (template, values = {}) => template.replace(/\{(\w+)\}/g, (all, key) => (key in values ? values[key] : all));
const localeName = () => (state.lang === "zh" ? "zh-CN" : "en-US");

const format = {
  count: (n) => Math.round(n).toLocaleString(localeName()),
  decimal: (n, digits = 1) => n.toLocaleString(localeName(), { minimumFractionDigits: digits, maximumFractionDigits: digits }),
  // Up to 9,999 in full, then 1.2万 or 12K.
  compact: (n) => (Math.abs(n) < 10000 ? format.count(n) : n.toLocaleString(localeName(), { notation: "compact", maximumFractionDigits: 1 })),
  percent(value, digits) {
    const p = value * 100;
    const auto = p === 0 || Math.abs(p) >= 10 ? 0 : Math.abs(p) >= 0.1 ? 1 : 2;
    return `${p.toLocaleString(localeName(), { minimumFractionDigits: digits ?? auto, maximumFractionDigits: digits ?? auto })}%`;
  },
  oneDigit: (value) => format.percent(value, 1),
  tick: (value) => `${Number((value * 100).toPrecision(3))}%`,
  signed: (value) => `${value > 0 ? "+" : "−"}${format.percent(Math.abs(value), 0)}`,
  date(iso, weekday = false) {
    const [y, m, d] = iso.split("-").map(Number);
    return new Intl.DateTimeFormat(localeName(), { month: "short", day: "numeric", ...(weekday && { weekday: "short", year: "numeric" }), timeZone: "UTC" })
      .format(new Date(Date.UTC(y, m - 1, d)));
  },
};

// ---- Small building blocks ------------------------------------------------------------------

function choice(options, selected, onChoose, label) {
  const group = h("div", { class: "choice", role: "group", "aria-label": label });
  for (const [value, text] of options) {
    group.append(h("button", {
      type: "button", "aria-pressed": String(value === selected),
      onclick: () => {
        for (const button of group.children) button.setAttribute("aria-pressed", String(button.textContent === text));
        onChoose(value);
      },
    }, text));
  }
  return group;
}

// A titled figure. `build(choice)` returns { title, note, legend, view, table }:
// `view` is an element, or { option, short } for ECharts; `table` adds the "show data" switch.
function figure({ choices, label, build }) {
  const box = h("figure", { class: "figure" });
  let chosen = choices?.[0][0];
  let asTable = false;
  const draw = () => {
    const parts = build(chosen);
    const view = asTable ? h("div", { class: "scroll tall" }, simpleTable(parts.table)) : content(parts);
    const t = words();
    box.replaceChildren(
      h("header", {},
        h("div", {}, h("h3", {}, parts.title), parts.note && h("p", { class: "quiet" }, parts.note)),
        (choices || parts.table || parts.toggle) && h("div", { class: "options" },
          choices && choice(choices, chosen, (value) => { chosen = value; draw(); }, label),
          parts.table && h("button", { class: "link", type: "button", "aria-pressed": String(asTable), onclick: () => { asTable = !asTable; draw(); } }, asTable ? t.showChart : t.showTable),
          parts.toggle)),
      !asTable && parts.legend ? parts.legend : "", view);
  };
  const content = (parts) => {
    if (parts.view instanceof Node) return parts.view;
    const container = h("div", { class: `chart${parts.view.short ? " short" : ""}` });
    mountChart(container, parts.view.option);
    return container;
  };
  draw();
  return box;
}

function simpleTable({ head, rows }) {
  const cell = (tag, value, i) => h(tag, { class: i > 0 ? "right" : null }, value);
  return h("table", { class: "data" }, h("thead", {}, h("tr", {}, head.map((c, i) => cell("th", c, i)))),
    h("tbody", {}, rows.map((row) => h("tr", {}, row.map((c, i) => cell("td", c, i))))));
}

function legend(items) {
  return h("div", { class: "legend" }, items.map(([text, ink, kind = "line"]) => h("span", { class: `key ${kind}`, vars: { color: ink } }, text)));
}

function section(id, intro, ...content) {
  const t = words()[id];
  return h("section", { class: "section", id },
    h("div", { class: "side" }, h("h2", {}, t.title), [intro].flat().map((text) => h("p", { class: "quiet" }, text))),
    h("div", { class: "body" }, content));
}

function notice(...lines) {
  return h("div", { class: "notice" },
    h("svg", { viewBox: "0 0 20 20", "aria-hidden": "true", fill: "none", stroke: "currentColor", "stroke-width": "1.6", "stroke-linejoin": "round" },
      h("path", { d: "M10 2.5 18.5 17h-17zM10 8v4.5M10 14.4v.6" })),
    h("div", {}, lines.filter(Boolean).map((line) => (typeof line === "string" ? h("p", {}, line) : line))));
}

// ---- Top of the page --------------------------------------------------------------------------

function drawBar() {
  const t = words();
  document.documentElement.lang = localeName();
  document.title = t.title;
  document.getElementById("bar").replaceChildren(
    h("strong", {}, t.title),
    h("nav", {}, Object.entries(t.nav).map(([id, text]) => h("a", { href: `#${id}` }, text))),
    h("div", { class: "tools" },
      h("button", { type: "button", "aria-label": t.switchLanguageLabel, onclick: () => { state.lang = state.lang === "zh" ? "en" : "zh"; draw(); } }, t.switchLanguage),
      h("button", { type: "button", "aria-label": t.switchTheme, title: t.switchTheme, onclick: () => setTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark") },
        h("svg", { viewBox: "0 0 18 18", "aria-hidden": "true" }, h("circle", { cx: 9, cy: 9, r: 6.5, fill: "none", stroke: "currentColor", "stroke-width": 1.5 }), h("path", { d: "M9 2.5a6.5 6.5 0 0 1 0 13z", fill: "currentColor" })))));
}

function setTheme(theme) {
  document.documentElement.dataset.theme = theme;
  try { localStorage.setItem("theme", theme); } catch { /* private window: the choice lasts until reload */ }
  redrawCharts();
}

function drawControls() {
  const t = words();
  const names = state.datasets.map((d) => [d.id, t.datasets[d.id] || d.name]);
  const picker = names.length > 1 && (payload.live && names.length > 3
    ? h("select", { "aria-label": t.datasetLabel, onchange: (e) => chooseDataset(e.target.value) }, names.map(([id, name]) => h("option", { value: id, selected: id === state.dataset }, name)))
    : choice(names, state.dataset, chooseDataset, t.datasetLabel));
  const note = t.notes[state.dataset] && h("p", { class: `quiet${payload.live ? " full" : ""}` }, t.notes[state.dataset]);
  if (!payload.live) return h("div", { class: "controls" }, picker, note);

  const current = state.datasets.find((d) => d.id === state.dataset);
  const days = (Date.parse(current.last_day) - Date.parse(current.first_day)) / 864e5 + 1;
  const ranges = [["all", t.range.all], ["60", t.range.last60], ["30", t.range.last30]].filter(([key]) => key === "all" || days > Number(key));
  const dateInput = (key, label) => h("input", {
    type: "date", "aria-label": label, value: state[key] || current[key === "start" ? "first_day" : "last_day"], min: current.first_day, max: current.last_day,
    onchange: (e) => { if (e.target.value) { state[key] = e.target.value; load(); } },
  });
  const file = h("input", { type: "file", accept: ".csv,.gz,.txt", hidden: true, onchange: () => file.files[0] && upload(file.files[0]) });
  return h("div", { class: "controls" }, picker,
    choice([...ranges, ["custom", t.range.custom]], state.range, chooseRange, t.range.label),
    state.range === "custom" && [dateInput("start", t.range.from), dateInput("end", t.range.to)],
    current.categories.length > 1 && h("select", { "aria-label": t.categoryLabel, onchange: (e) => { state.category = e.target.value; load(); } },
      h("option", { value: "" }, t.allCategories), current.categories.map((c) => h("option", { value: c, selected: c === state.category }, c))),
    h("div", { class: "push" }, file,
      h("a", { class: "button plain", href: `/api/users.csv?${query()}` }, t.exportUsers),
      h("button", { class: "button", type: "button", onclick: () => file.click() }, t.upload)),
    note);
}

function hero(r, fresh = true) {
  const t = words(), f = r.funnel;
  const least = 100;
  if (f.viewed < least) return h("section", { class: "hero" }, h("div", {}, h("h1", {}, t.heroFew), h("p", {}, fill(t.heroFewText, { n: f.viewed, least, days: f.window_days }))));
  const per = (n) => Math.round((n / f.viewed) * 1000);
  const deal = per(f.bought_after_intent + f.bought_directly);
  const direct = Math.min(deal, per(f.bought_directly));
  const intent = per(f.intent - f.bought_after_intent);
  const counts = { deal, intent, view: 1000 - deal - intent };
  const columns = innerWidth < 560 ? 25 : innerWidth < 1000 ? 40 : 50;
  const key = (kind, ink) => h("span", { class: "key", vars: { color: `var(--${ink})` } }, h("span", {}, t.heroLegend[kind], h("b", {}, counts[kind])));
  return h("section", { class: "hero" },
    h("div", {},
      h("h1", {}, h("span", {}, t.heroViews), h("span", {}, deal > 1 ? fill(t.heroDeals, { n: format.count(deal) }) : deal ? t.heroDealsOne : t.heroDealsFew)),
      h("p", {}, fill(deal >= 5 ? t.heroText : t.heroTextPlain, { days: f.window_days, intent: deal - direct, direct })),
      h("p", { class: "quiet" }, t.heroUnit)),
    h("figure", {}, unitGrid(counts, columns, fill(t.heroAria, counts), t.heroLegend, fresh),
      h("figcaption", {}, key("deal", "deal"), key("intent", "intent"), key("view", "view-pale"))));
}

function headline(r) {
  const t = words(), o = r.overview;
  const value = { users: format.count(o.users), sessions: format.count(o.sessions), orders: format.count(o.orders), buyers: format.count(o.buyers) };
  const keys = ["users", "sessions", "session_conversion", "orders"];
  if (o.revenue !== null) {
    value.revenue = format.compact(o.revenue);
    value.order_value = o.order_value === null ? "–" : format.count(o.order_value);
    keys.push("revenue", "order_value");
  } else keys.push("buyers");
  if (o.repeat_rate) keys.push("repeat_rate");
  const rates = { session_conversion: o.session_conversion, repeat_rate: o.repeat_rate };
  const strip = h("dl", { class: "kpis" }, keys.map((key) => {
    const [name, meaning] = t.kpi[key];
    const rate = rates[key];
    const change = o.recent?.change[key === "session_conversion" ? "conversion" : key];
    return h("div", {}, h("dt", {}, name), h("dd", {}, rate ? format.percent(rate.value, rate.value < 0.2 ? 1 : 0) : value[key]),
      change !== null && change !== undefined && h("small", { class: "change" },
        fill(t.recent, { days: o.recent.days, change: Math.abs(change) < 0.005 ? t.unchanged : format.signed(change) })),
      h("small", {}, fill(meaning, { gap: r.meta.session_gap_minutes })));
  }));
  const source = o.source_purchase_sessions != null && h("p", { class: "quiet" }, fill(t.sourceSessions, {
    count: format.count(o.source_purchase_sessions), missing: format.count(o.missing_purchase_sessions), gap: r.meta.session_gap_minutes,
  }));
  return [strip, source, o.recent && h("p", { class: "quiet" }, fill(t.recentNote, { days: o.recent.days }))];
}

function findings(r) {
  const t = words().findings;
  const target = { funnel: "conversion", category: "categories", segment: "segments", data: "quality" };
  const listed = r.insights.filter((i) => i.kind === "finding");
  const none = r.insights.filter((i) => i.kind === "none");
  const shown = state.showAllFindings ? listed : listed.slice(0, 5);
  const row = (item) => h("li", {},
    h("div", {}, h("h3", {}, item.title[state.lang]), h("p", { class: "quiet" }, item.detail[state.lang])),
    h("p", { class: "action" }, item.action?.[state.lang]),
    h("a", { class: "link", href: `#${target[item.topic] || item.topic}` }, t.see));
  return section("findings", t.intro,
    !listed.length && !none.length && h("p", {}, t.empty),
    listed.length > 0 && h("div", {}, h("ul", { class: "findings" }, shown.map(row)),
      listed.length > 5 && h("button", { class: "link", type: "button", onclick: () => { state.showAllFindings = !state.showAllFindings; drawPage(); } },
        state.showAllFindings ? t.less : fill(t.more, { n: listed.length - 5 }))),
    none.length > 0 && h("div", { class: "tested" }, h("h3", {}, t.noneTitle),
      h("ul", {}, none.map((item) => h("li", {}, h("b", {}, item.title[state.lang]), h("p", { class: "quiet" }, item.detail[state.lang]))))));
}

// ---- Sections -----------------------------------------------------------------------------------

function time(r) {
  const t = words().time, trends = r.trends;
  const daily = figure({
    label: t.title,
    choices: ["orders", "sessions", "users", "revenue"].filter((k) => k !== "revenue" || r.meta.has_price).map((k) => [k, t.metrics[k]]),
    build: (metric) => {
      const values = trends.daily[metric];
      const ink = metric === "orders" || metric === "revenue" ? "deal" : "view";
      const episodes = trends.episodes.map((e) => ({ start: e.start, end: e.end, label: metric !== "orders" ? "" : e.ratio > 1 ? fill(t.times, { n: format.decimal(e.ratio) }) : fill(t.timesLow, { n: format.percent(e.ratio) }) }));
      return {
        title: fill(t.daily, { metric: t.metrics[metric] }), note: t.dailyNote,
        view: { option: dailyChart({ dates: trends.dates, values, ink, episodes, words: t, format: format.compact, formatDate: format.date, description: fill(t.daily, { metric: t.metrics[metric] }) }) },
        table: { head: [t.date, t.metrics[metric]], rows: trends.dates.map((d, i) => [format.date(d, true), format.count(values[i])]) },
      };
    },
  });
  return section("time", t.intro, daily, weekHeat(r));
}

function weekHeat(r) {
  const t = words().time;
  let numbers = false;
  return figure({
    label: t.heat,
    choices: [["sessions", t.metrics.sessions], ["orders", t.metrics.orders]],
    build: (metric) => {
      const grid = r.trends.heatmap[metric], totals = r.trends.hours[metric];
      const top = Math.max(...grid.flat(), 1e-9), peak = Math.max(...totals, 1), all = totals.reduce((a, b) => a + b, 0) || 1;
      const deal = metric === "orders";
      const ramp = { low: `var(--heat${deal ? "-deal" : ""}-low)`, high: `var(--heat${deal ? "-deal" : ""}-high)` };
      const digits = top < 10 ? 1 : 0;
      const table = h("table", { class: `heat week${numbers ? " numbers" : ""}`, vars: ramp },
        h("thead", {},
          h("tr", {}, h("th", { class: "name" }), totals.map((n, hour) => tip.attach(
            h("th", { class: "column", "aria-label": fill(t.hourTip, { hour, n: format.count(n), share: format.percent(n / all) }) }, h("i", { vars: { share: n / peak, color: `var(--${deal ? "deal" : "view"})` } })),
            fill(t.hourTip, { hour, n: format.count(n), share: format.percent(n / all) })))),
          h("tr", {}, h("th", { class: "name" }), totals.map((_, hour) => h("th", { class: "hour", scope: "col" }, hour)))),
        h("tbody", {}, grid.map((row, day) => h("tr", {}, h("th", { class: "name", scope: "row" }, t.weekdays[day]), row.map((value, hour) =>
          tip.attach(h("td", { class: value / top > 0.6 ? "dark" : null, vars: { level: value / top } }, h("span", {}, format.decimal(value, digits))),
            fill(t.heatTip, { day: t.weekdays[day], hour, n: format.decimal(value, digits) })))))));
      const toggle = h("button", { class: "link", type: "button", onclick: () => {
        numbers = !numbers; table.classList.toggle("numbers", numbers); toggle.textContent = numbers ? words().showChart : words().showTable;
      } }, numbers ? words().showChart : words().showTable);
      return {
        title: t.heat, note: fill(t.heatNote, { metric: state.lang === "zh" ? t.metrics[metric] : t.metrics[metric].toLowerCase() }),
        toggle,
        legend: h("div", { class: "legend" }, h("span", { class: "ramp", vars: ramp }, t.low, h("i"), t.high)),
        view: h("div", { class: "scroll" }, table),
      };
    },
  });
}

// Ranked or ordered bars as a table: name, bar, value.
function barTable(rows, ink) {
  const top = Math.max(...rows.map((row) => row.share), 1e-9);
  return h("table", { class: "data" }, h("tbody", {}, rows.map((row) => h("tr", {}, h("th", { scope: "row" }, row.name), h("td", { style: "width:62%" }, meter(row.share / top, row.text, ink))))));
}

function conversion(r) {
  const t = words().conversion, f = r.funnel, days = f.window_days;
  const paths = Object.entries(f.paths).sort((a, b) => b[1] - a[1]).map(([key, n]) => ({ name: t.pathNames[key], share: n / f.paths_total, text: format.percent(n / f.paths_total) }));
  const deals = f.time_to_purchase.reduce((a, b) => a + b, 0);
  const speed = f.time_to_purchase.slice(0, days > 3 ? 5 : days > 1 ? 4 : 3).map((n, i) => ({ name: fill(t.speedNames[i], { days }), share: deals ? n / deals : 0, text: format.percent(deals ? n / deals : 0) }));
  const points = f.reach.filter((p) => p.rate !== null);
  const dayName = (n) => fill(t.daysShort, { n });
  return section("conversion", fill(t.intro, { days }),
    f.untraceable_share >= 0.2 && notice(fill(t.warning, { share: format.percent(f.untraceable_share) })),
    h("div", { class: "pair" },
      f.paths_total > 0 && figure({ build: () => ({ title: t.paths, note: fill(t.pathNote, { days, n: format.count(f.paths_total) }), view: barTable(paths, "deal") }) }),
      deals > 0 && figure({ build: () => ({ title: t.speed, note: fill(t.speedNote, { n: format.count(deals) }), view: barTable(speed, "deal") }) })),
    points.length > 1 && figure({ build: () => ({
      title: t.reach, note: t.reachNote,
      view: { short: true, option: reachChart({ points, format: format.tick, exact: format.oneDigit, words: { axis: t.reachDays, series: t.reachSeries, days: dayName, label: format.percent(points.at(-1).rate, 1) }, description: t.reach }) },
      table: { head: [t.reachDays, t.reachSeries], rows: points.map((p) => [dayName(p.days), format.percent(p.rate, 1)]) },
    }) }));
}

function categories(r) {
  const t = words().categories, c = r.categories;
  const rows = c.rows.filter((row) => row.conversion);
  const sort = { key: "conversion", down: true };
  const box = h("div", { class: "scroll" });
  const value = { name: (x) => x.name, traffic: (x) => x.traffic_share, conversion: (x) => x.conversion.value, intent: (x) => x.intent_rate, purchases: (x) => x.purchases, revenue: (x) => x.revenue };
  const top = Math.max(...rows.map((x) => x.traffic_share), 1e-9);
  // Tiny categories have huge intervals; the scale follows the larger ones and cuts those off.
  const big = rows.filter((x) => x.traffic_share >= 0.01);
  const max = niceMax(Math.max(...(big.length ? big : rows).map((x) => x.conversion.high), 0.001));
  const drawTable = () => {
    const sorted = [...rows].sort((a, b) => {
      const [x, y] = [value[sort.key](a), value[sort.key](b)];
      return (typeof x === "string" ? y.localeCompare(x, localeName()) : y - x) * (sort.down ? 1 : -1);
    });
    const head = (key, right = true) => h("th", { scope: "col", class: right ? "right" : null, "aria-sort": sort.key === key ? (sort.down ? "descending" : "ascending") : null },
      h("button", { type: "button", title: fill(t.sort, { name: t[key] }), onclick: () => { sort.down = sort.key === key ? !sort.down : key !== "name"; sort.key = key; drawTable(); } }, t[key]));
    box.replaceChildren(h("table", { class: "data" },
      h("thead", {}, h("tr", {}, head("name", false), head("conversion"), h("th", { scope: "col", style: "width:34%" }, t.interval, rangeScale(max, format.tick)), head("traffic", false), head("intent"), head("purchases"), r.meta.has_price && head("revenue"))),
      h("tbody", {}, sorted.map((row) => h("tr", {},
        h("th", { scope: "row" }, row.name, row.verdict && h("span", { class: "tag" }, t[row.verdict])),
        h("td", { class: "right" }, format.percent(row.conversion.value)),
        h("td", {}, tip.attach(rangeMark({ ...row.conversion, max, overall: c.overall.value, ink: row.verdict === "strong" ? "deal" : row.verdict === "weak" ? "view" : "line-strong" }),
          `${format.percent(row.conversion.value)}  ${fill(words().interval, { low: format.percent(row.conversion.low), high: format.percent(row.conversion.high) })}`)),
        h("td", {}, meter(row.traffic_share / top, format.percent(row.traffic_share), "view")),
        h("td", { class: "right" }, format.percent(row.intent_rate)),
        h("td", { class: "right" }, format.count(row.purchases)),
        r.meta.has_price && h("td", { class: "right" }, row.revenue === null ? "–" : format.compact(row.revenue)))))));
  };
  if (rows.length) drawTable();

  const k = c.concentration;
  const concentration = k && figure({ build: () => ({
    title: t.concentration,
    note: fill(k.share > k.by_luck_high * 1.1 ? t.concentrationText : t.concentrationNone, { share: format.percent(k.share), luck: format.percent(k.by_luck) }),
    view: h("table", { class: "data" }, h("tbody", {}, [[t.actual, k.share, "deal"], [t.luck, k.by_luck, "line-strong"]].map(([name, share, ink]) =>
      h("tr", {}, h("th", { scope: "row" }, name), h("td", { style: "width:70%" }, meter(share, format.percent(share), ink)))))),
  }) });
  const items = figure({ build: () => ({
    title: t.topItems,
    view: h("div", { class: "scroll" }, h("table", { class: "data" }, h("thead", {}, h("tr", {}, h("th", {}, t.item), h("th", {}, t.name), h("th", { class: "right" }, t.views), h("th", { class: "right" }, t.purchases))),
      h("tbody", {}, c.top_items.map((x) => h("tr", {}, h("th", { scope: "row" }, x.item), h("td", {}, x.category), h("td", { class: "right" }, format.count(x.views)), h("td", { class: "right" }, format.count(x.purchases))))))),
  }) });
  return section("categories", t.intro,
    r.funnel.untraceable_share >= 0.2 && notice(fill(words().conversion.warning, { share: format.percent(r.funnel.untraceable_share) })),
    rows.length > 0 && figure({ build: () => ({
      title: c.count > c.rows.length ? fill(t.captionMany, { shown: c.rows.length, all: format.count(c.count) }) : t.caption,
      legend: legend([[fill(t.overall, { n: format.percent(c.overall.value) }), "var(--ink-2)", "line dashed"], [t.strong, "var(--deal)", ""], [t.weak, "var(--view)", ""]]),
      view: box,
    }) }),
    h("div", { class: "pair" }, concentration, items));
}

function retention(r) {
  const t = words().retention, data = r.retention, period = data.period_days;
  if (!data.curve.length && data.cohorts.length < 2) return section("retention", t.intro, h("p", {}, t.short));
  const dayName = (n) => fill(t.day, { n });
  const curve = data.curve.length > 2 && figure({ build: () => ({
    title: t.curve, note: data.skipped_days ? fill(t.curveNote, { days: data.skipped_days }) : t.curveNoteAll,
    view: { option: retentionChart({ curve: data.curve, format: format.tick, exact: format.oneDigit, words: { day: dayName, rate: t.rate, interval: words().categories.interval }, description: t.curve }) },
    table: { head: [dayName("N"), t.users, t.rate, words().categories.interval], rows: data.curve.map((x) => [dayName(x.age), format.count(x.users), format.percent(x.rate, 1), `${format.percent(x.low, 1)}–${format.percent(x.high, 1)}`]) },
  }) });
  const width = Math.max(...data.cohorts.map((c) => c.rates.length), 1);
  const later = data.cohorts.filter((c) => c.users >= 20).slice(1).flatMap((c) => c.rates.slice(1));
  const top = Math.max(...(later.length ? later : [1]), 0.01);
  const ageText = (n) => fill(t.later[period], { n });
  const complete = data.cohorts.filter((c) => c.rates.length > 1); // the newest group has no later period yet
  const rows = complete.filter((c) => c.users >= 20);
  const cohorts = rows.length > 1 && figure({ build: () => ({
    title: t.cohort[period], note: [t.cohortNote[period], rows.length < complete.length && fill(t.cohortSmall, { n: 20 })].filter(Boolean).join(" "),
    view: h("div", { class: "scroll" }, h("table", { class: "heat cohorts", vars: { low: "var(--heat-low)", high: "var(--heat-high)" } },
      h("thead", {}, h("tr", {}, h("th", { class: "name" }, t.cohortStart[period]), h("th", { class: "size" }, t.users), Array.from({ length: width - 1 }, (_, i) => h("th", { class: "hour", scope: "col" }, i ? i + 1 : ageText(1))))),
      h("tbody", {}, rows.map((c) => h("tr", {}, h("th", { class: "name", scope: "row" }, format.date(c.start)), h("th", { class: "size" }, format.count(c.users)),
        Array.from({ length: width - 1 }, (_, i) => {
          const rate = c.rates[i + 1];
          if (rate === undefined) return h("td", { class: "empty" });
          const level = Math.min(1, rate / top);
          return tip.attach(h("td", { class: level > 0.6 ? "dark" : null, vars: { level } }, h("span", {}, format.percent(rate, 0))),
            fill(t.tip, { start: format.date(c.start), users: format.count(c.users), age: ageText(i + 1), rate: format.percent(rate, 1) }));
        })))))),
  }) });
  return section("retention", t.intro, curve, cohorts);
}

function segments(r) {
  const t = words().segments, s = r.segments;
  if (!s.rows.length) return null;
  const laterMax = niceMax(Math.max(...s.rows.map((x) => x.later?.high || 0), 0.01));
  const top = (key) => Math.max(...s.rows.map((x) => x[key] || 0), 1e-9);
  const share = (row, key, ink) => h("td", {}, row[key] === null || row[key] === 0 ? h("span", { class: "quiet" }, "–") : meter(row[key] / top(key), format.percent(row[key]), ink));
  const table = h("table", { class: "data" },
    h("thead", {}, h("tr", {}, h("th", {}, t.name), h("th", { class: "right" }, t.users), h("th", {}, t.share), h("th", {}, t.orders), r.meta.has_price && h("th", {}, t.revenue),
      s.horizon_days > 0 && h("th", { style: "width:26%" }, fill(t.later, { days: s.horizon_days }), rangeScale(laterMax, format.tick)))),
    h("tbody", {}, s.rows.map((row) => h("tr", {},
      h("th", { scope: "row" }, row.name[state.lang], h("small", {}, t.descriptions[row.key])),
      h("td", { class: "right" }, format.count(row.users)), share(row, "share", "view"), share(row, "order_share", "deal"), r.meta.has_price && share(row, "revenue_share", "deal"),
      s.horizon_days > 0 && h("td", {}, row.later && tip.attach(rangeMark({ value: row.later.rate, low: row.later.low, high: row.later.high, max: laterMax, overall: null, ink: "deal" }),
        `${format.percent(row.later.rate, 1)}  ${fill(words().interval, { low: format.percent(row.later.low, 1), high: format.percent(row.later.high, 1) })}  n=${row.later.users}`))))));
  const rules = s.rules.recent_days !== null && [fill(t.rulesRecent, { n: s.rules.recent_days }), fill(t.rulesFrequent, { n: s.rules.frequent_orders }),
    s.rules.high_value !== null && fill(t.rulesValue, { n: format.count(s.rules.high_value) })].filter(Boolean);
  return section("segments", [t.intro, rules && t.rulesNote], figure({ build: () => ({
    title: t.caption, note: s.horizon_days > 0 && [fill(t.laterNote, { days: s.horizon_days }), s.backtest_p < 0.01 ? t.backtestGood : t.backtestBad].join(state.lang === "zh" ? "" : " "),
    legend: rules && h("div", { class: "legend" }, rules.map((rule) => h("span", {}, rule))),
    view: h("div", { class: "scroll" }, table),
  }) }));
}

function model(r) {
  const t = words().model, m = r.model;
  if (m.status !== "ok") return section("model", fill(t.intro, { days: m.horizon_days || 7 }), h("p", {}, m.status === "too_short" ? t.tooShort : t.tooFew));
  const chosen = m.models.find((x) => x.name === m.chosen);
  const facts = fill(t.facts, { rows: format.count(m.train_rows), snapshots: m.train_snapshots, users: format.count(m.test_users), buyers: format.count(m.test_buyers) });
  const gain = figure({ build: () => ({
    title: t.gain, note: t.gainNote,
    legend: legend([[t.names[m.chosen], "var(--deal)"], [t.names.rule, "var(--ink-2)"], [t.random, "var(--line-strong)", "line dashed"]]),
    view: { option: gainChart({ model: m.gain[m.chosen], rule: m.gain.rule, format: format.tick, exact: format.oneDigit, words: { contacted: t.contacted, model: t.names[m.chosen], rule: t.names.rule, random: t.random, label: format.percent(chosen.top10_captured, 0) }, description: t.gain }) },
    table: { head: [t.contacted, t.names[m.chosen], t.names.rule, t.random], rows: m.gain.rule.map((y, i) => [format.percent(i / 20, 0), format.percent(m.gain[m.chosen][i], 0), format.percent(y, 0), format.percent(i / 20, 0)]) },
  }) });
  const compare = figure({ build: () => ({
    title: t.compare, note: t.ruleNote,
    view: h("div", { class: "scroll" }, h("table", { class: "data" }, h("thead", {}, h("tr", {}, h("th", {}, t.method), h("th", { class: "right" }, t.auc), h("th", { class: "right" }, t.interval), h("th", { class: "right wrap" }, t.top10))),
      h("tbody", {}, m.models.map((x) => h("tr", { class: x.name === m.chosen && m.useful ? "total" : null }, h("th", { scope: "row" }, t.names[x.name], x.name === m.chosen && m.useful && h("span", { class: "tag" }, t.chosen)),
        h("td", { class: "right" }, x.auc.toFixed(2)), h("td", { class: "right" }, `${x.auc_low.toFixed(2)}–${x.auc_high.toFixed(2)}`), h("td", { class: "right" }, format.percent(x.top10_captured, 0))))))),
  }) });
  const short = m.short_days;
  const importance = figure({ build: () => ({ title: t.importance, note: t.importanceNote,
    view: barTable(m.importance.filter((x) => x.drop > 0.001).slice(0, 6).map((x) => ({ name: fill(t.features[x.feature], { short }), share: x.drop, text: x.drop.toFixed(3) })), "ink-2") }) });
  const calibration = figure({ build: () => ({ title: t.calibration, note: t.calibrationNote,
    view: simpleTable({ head: [t.group, t.predicted, t.actual], rows: m.calibration.map((x, i) => [t.groups[i], format.percent(x.predicted, 1), format.percent(x.actual, 1)]) }) }) });
  const warning = !m.useful && notice(chosen.auc_low <= 0.5 ? t.useless : fill(t.weak, { low: chosen.auc_low.toFixed(2) }));
  return section("model", [fill(t.intro, { days: m.horizon_days }), facts], warning,
    h("div", { class: "pair wide-left" }, gain, compare), h("div", { class: "pair" }, m.useful && importance, calibration));
}

function quality(r) {
  const t = words().quality, q = r.quality, meta = r.meta;
  const extra = [["sampled", q.rows_sampled_out], ["malformed", q.rows_malformed]].map(([key, rows]) => ({ key, rows }));
  const steps = [...extra, ...q.steps].filter((s) => s.rows > 0);
  const row = (name, rows, what, kind) => h("tr", { class: kind }, h("th", { scope: "row", class: "wrap" }, name), h("td", { class: "right" }, format.count(rows)), h("td", { class: "wrap" }, what));
  const values = { first: meta.first_day, last: meta.last_day, days: meta.days, format: t.formats[q.format], gap: meta.session_gap_minutes,
    timezone: q.timezone ? fill(t.zone, { timezone: q.timezone }) : t.localTime };
  return section("quality", [t.intro, payload.live && t.filtered].filter(Boolean),
    h("div", { class: "pair wide-left" },
      figure({ build: () => ({ title: t.caption, view: h("div", { class: "scroll" }, h("table", { class: "data" },
        h("thead", {}, h("tr", {}, h("th", {}, t.step), h("th", { class: "right" }, t.rows), h("th", {}, t.what))),
        h("tbody", {}, row(t.read, q.rows_read, "", "total"),
          steps.map((s) => row([t.steps[s.key][0], s.values?.length ? h("small", {}, s.values.join(", ")) : null], s.rows, fill(t.steps[s.key][1], s))),
          row(t.clean, q.rows_clean, "", "total")))) }) }),
      figure({ build: () => ({ title: t.settings, view: h("dl", { class: "facts" }, Object.entries(t.items).map(([key, [name, text]]) =>
        [h("dt", {}, name), h("dd", {}, fill(text, key === "window" ? { days: meta.window_days } : values))])) }) })));
}

// ---- Drawing and loading ---------------------------------------------------------------------------

function draw() { drawBar(); drawPage(); }

function drawPage() {
  const r = state.result;
  const parts = [state.datasets.length ? drawControls() : null, state.message && notice(state.message[state.lang])];
  if (r) {
    const warnings = r.insights.filter((i) => i.kind === "warning");
    parts.push(warnings.map((w) => notice(h("h3", {}, w.title[state.lang]), w.detail[state.lang], w.action?.[state.lang])),
      hero(r), headline(r), findings(r), time(r), conversion(r), categories(r), retention(r), segments(r), model(r), quality(r),
      h("footer", { class: "quiet" }, fill(words().footer, { version: r.meta.version })));
  }
  page.replaceChildren(...parts.flat(Infinity).filter(Boolean));
  watchSections();
}

let watcher;
function watchSections() {
  watcher?.disconnect();
  watcher = new IntersectionObserver((entries) => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      for (const link of document.querySelectorAll(".bar nav a")) {
        if (link.hash === `#${entry.target.id}`) link.setAttribute("aria-current", "true"); else link.removeAttribute("aria-current");
      }
    }
  }, { rootMargin: "-20% 0px -70% 0px" });
  for (const element of page.querySelectorAll(".section")) watcher.observe(element);
}

const query = () => new URLSearchParams(Object.entries({ dataset: state.dataset, start: state.start, end: state.end, category: state.category }).filter(([, v]) => v)).toString();

async function request(url, options) {
  let response;
  try { response = await fetch(url, options); } catch { throw { zh: TEXT.zh.networkError, en: TEXT.en.networkError }; }
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw body.error || { zh: `出错了（${response.status}）`, en: `Something went wrong (${response.status})` };
  return body;
}

// While new numbers are on their way the old ones stay visible, only paler.
async function busy(message, work) {
  page.classList.add("busy");
  page.setAttribute("aria-busy", "true");
  document.getElementById("tip").hidden = true;
  const note = h("div", { class: "tip", role: "status", style: "transform:translate(calc(50vw - 50%), 64px)" }, message);
  document.body.append(note);
  try { await work(); state.message = null; } catch (error) {
    if (!error.zh) console.error(error);
    state.message = error.zh ? error : { zh: String(error), en: String(error) };
  }
  note.remove();
  page.classList.remove("busy");
  page.removeAttribute("aria-busy");
  drawPage();
}

function load() {
  if (!payload.live) {
    state.result = payload.datasets.find((d) => d.id === state.dataset).result;
    return drawPage();
  }
  return busy(words().loading, async () => { state.result = await request(`/api/analysis?${query()}`); });
}

function chooseDataset(id) {
  Object.assign(state, { dataset: id, range: "all", start: "", end: "", category: "" });
  return load();
}

function chooseRange(range) {
  const last = state.datasets.find((d) => d.id === state.dataset).last_day;
  state.range = range;
  if (range === "custom") return drawPage();
  state.end = "";
  state.start = range === "all" ? "" : new Date(Date.parse(last) - (Number(range) - 1) * 864e5).toISOString().slice(0, 10);
  return load();
}

function upload(file) {
  return busy(fill(words().uploading, { name: file.name }), async () => {
    const added = await request(`/api/datasets?name=${encodeURIComponent(file.name)}`, { method: "POST", body: file });
    state.datasets = added.datasets;
    Object.assign(state, { dataset: added.id, range: "all", start: "", end: "", category: "" });
    state.result = await request(`/api/analysis?${query()}`);
  });
}

async function begin() {
  let saved = null;
  try { saved = localStorage.getItem("theme"); } catch { /* storage not available */ }
  document.documentElement.dataset.theme = saved || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  drawBar();
  if (!payload.live) {
    state.datasets = payload.datasets.map(({ id, result }) => ({ id, name: result.meta.name }));
    state.dataset = state.datasets.some((d) => d.id === params.get("data")) ? params.get("data") : state.datasets[0].id;
    load();
  } else {
    await busy(words().loading, async () => {
      state.datasets = await request("/api/datasets");
      state.dataset = state.datasets[0].id;
      state.result = await request(`/api/analysis?${query()}`);
    });
    addEventListener("dragover", (event) => { event.preventDefault(); document.body.classList.add("dropping"); });
    addEventListener("dragleave", (event) => { if (!event.relatedTarget) document.body.classList.remove("dropping"); });
    addEventListener("drop", (event) => {
      event.preventDefault();
      document.body.classList.remove("dropping");
      if (event.dataTransfer.files[0]) upload(event.dataTransfer.files[0]);
    });
  }
  if (location.hash) document.getElementById(location.hash.slice(1))?.scrollIntoView();
}

let columnsBefore = innerWidth < 560 ? 0 : innerWidth < 1000 ? 1 : 2;
addEventListener("resize", () => { // the 1,000 cells use fewer columns on narrow screens
  const columns = innerWidth < 560 ? 0 : innerWidth < 1000 ? 1 : 2;
  if (columns !== columnsBefore && state.result) { columnsBefore = columns; page.querySelector(".hero").replaceWith(hero(state.result, false)); }
});

begin();
