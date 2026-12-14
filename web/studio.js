const $ = (id) => document.getElementById(id),
  $$ = (sel) => [...document.querySelectorAll(sel)];
let rows = [],
  zones = [],
  selected = new Set(),
  page = 0,
  current = 0,
  sortBy = "",
  direction = 1,
  editing,
  output = "",
  ready = false,
  working = false,
  timer,
  toastTimer,
  bridge,
  id = 0,
  pending = new Map();
function api(op, data = {}) {
  return new Promise((resolve, reject) => {
    pending.set(++id, { resolve, reject });
    bridge.call(id, op, JSON.stringify(data));
  });
}
function notify(msg) {
  $("toast").hidden = false;
  $("toast").textContent = msg;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => ($("toast").hidden = true), 6500);
}
window.onunhandledrejection = (e) =>
  notify(e.reason.message || String(e.reason));
function button(name, fn, el) {
  let b = document.createElement("button");
  b.textContent = name;
  b.onclick = fn;
  el.append(b);
  return b;
}
function config() {
  let c = {
    zones,
    output,
    days: $$("#days input").flatMap((b, i) => (b.checked ? [i] : [])),
  };
  for (let e of $$("[data-c]"))
    c[e.id] =
      e.type === "checkbox"
        ? e.checked
        : e.type === "number"
          ? Number(e.value)
          : e.value;
  return c;
}
function restore(c) {
  if (!c) return;
  $("includeNote").checked = false;
  for (let e of $$("[data-c]"))
    if (e.id in c) {
      if (e.type === "checkbox") e.checked = c[e.id];
      else e.value = c[e.id];
    }
  zones = c.zones || [];
  $$("#days input").forEach((b, i) => (b.checked = c.days.includes(i)));
  if ("output" in c) output = c.output;
  style();
  if (ready) mapReset();
}
function style() {
  document.body.classList.toggle("light", $("theme").value === "light");
  document.body.style.zoom =
    Math.min(160, Math.max(70, +$("scale").value)) / 100;
  $$(".output").forEach(
    (e) =>
      (e.textContent =
        output || "Отчёты сохраняются в GeoStampStudio / Reports"),
  );
}
async function task(op, data = {}) {
  if (working) throw Error("Дождитесь завершения операции");
  working = true;
  $("status").textContent = "Выполняется…";
  try {
    return await api(op, { c: config(), ...data });
  } finally {
    working = false;
    $("status").textContent = "Готово";
  }
}
function autosave() {
  if (!ready) return;
  clearTimeout(timer);
  timer = setTimeout(() => api("auto", { c: config() }), 300);
}
function show(i, touring = false) {
  if (i !== 2 && $("mapFrame").classList.contains("expanded")) mapScreen(false);
  if (!touring) closeCoach();
  if (current === 10 && i !== 10 && !touring && photoDirty &&
      !confirm("Уйти без применения текущих настроек редактора?")) return;
  if (current === 10 && i !== 10) photoDirty = false;
  if (i === 10 && current !== 10) openEditor();
  current = i;
  $$("section").forEach((s, j) => s.classList.toggle("active", i === j));
  $$("nav button").forEach((s, j) => s.classList.toggle("active", i === +s.dataset.step));
  $("table").hidden = ![1, 4].includes(i);
  if (i === 1 || i === 4) {
    $(i === 1 ? "photos" : "preview").append($("table"));
    table();
  }
  if (i === 2)
    requestAnimationFrame(() => {
      mapRefresh();
      areas();
    });
  if ([0, 7, 8].includes(i))
    list(i === 0 ? "project" : i === 7 ? "history" : "template");
  document.querySelector("article").scrollTop = 0;
}
function refresh(redraw = true) {
  $("total").textContent = rows.length;
  $("counter").textContent = rows.length + " фото";
  $("planned").textContent = rows.filter((r) => r.point && r.stamp).length;
  $("verified").textContent = rows.filter(
    (r) => r.status === "Проверено",
  ).length;
  $("errors").replaceChildren();
  for (let r of rows.filter((r) => r.error).slice(0, 50)) {
    let p = document.createElement("p");
    p.className = "bad";
    p.textContent = r.name + " · " + r.error;
    $("errors").append(p);
  }
  if (redraw && (current === 1 || current === 4)) table();
  if (current === 2) mapRefresh();
  autosave();
}
function ordered() {
  let ids = rows.map((r, i) => i);
  if (sortBy)
    ids.sort(
      (a, b) =>
        direction *
        String(rows[a][sortBy] ?? "").localeCompare(
          String(rows[b][sortBy] ?? ""),
          "ru",
          { numeric: true },
        ),
    );
  return ids;
}
function visible() {
  return ordered().filter(
    (i) =>
      rows[i].name.toLowerCase().includes($("filter").value.toLowerCase()) &&
      (!$("state").value || rows[i].status === $("state").value),
  );
}
function thumb(i, img) {
  api("thumb", { id: i })
    .then((src) => {
      if (img.isConnected && src && (img !== $("image") || editing === i)) img.src = src;
    })
    .catch(() => {
      if (img.isConnected) img.alt = "Нет превью";
    });
}
function table() {
  let ids = visible(),
    body = document.querySelector("tbody"),
    head = document.querySelector("thead");
  page = Math.max(0, Math.min(page, Math.ceil(ids.length / 60) - 1));
  head.replaceChildren();
  body.replaceChildren();
  let cols = {
    id: "№",
    pic: "Фото",
    name: "Имя ↕",
    size: "Байт ↕",
    resolution: "Размер",
    conversion: "Формат",
    lat: "Широта",
    lon: "Долгота",
    old: "Дата ↕",
  };
  if (current === 4)
    Object.assign(cols, {
      y: "Новая φ",
      x: "Новая λ",
      stamp: "Новое время",
      diff: "Сдвиг",
      zone: "Область",
    });
  cols.adjustments = "Правки";
  cols.status = "Статус";
  cols.error = "Ошибка";
  let tr = head.insertRow();
  for (let [k, v] of Object.entries(cols)) {
    let th = document.createElement("th");
    th.textContent = v;
    tr.append(th);
    if (v.includes("↕"))
      th.onclick = () => {
        direction = sortBy === k ? -direction : 1;
        sortBy = k;
        table();
      };
  }
  for (let i of ids.slice(page * 60, page * 60 + 60)) {
    let r = rows[i],
      line = body.insertRow(),
      diff = "—";
    if (r.point && r.lat != null && r.lon != null)
      diff =
        (
          111.2 *
          Math.hypot(
            r.point[1] - r.lat,
            (r.point[0] - r.lon) * Math.cos((r.lat * Math.PI) / 180),
          )
        ).toFixed(2) + " км";
    line.classList.toggle("chosen", selected.has(i));
    for (let k in cols) {
      let cell = line.insertCell();
      if (k === "id") {
        let box = document.createElement("input");
        box.type = "checkbox";
        box.checked = selected.has(i);
        box.onchange = () => {
          box.checked ? selected.add(i) : selected.delete(i);
          line.classList.toggle("chosen", box.checked);
          count();
        };
        cell.append(box, " " + (i + 1));
      } else if (k === "pic") {
        let img = new Image();
        cell.append(img);
        thumb(i, img);
      } else if (k === "adjustments") button(r.adjustments ? "✓ JPEG" : "Изменить", () => { show(10); loadPhoto(i); }, cell);
      else if (k === "name") button(r.name, () => edit(i), cell);
      else
        cell.textContent =
          { x: r.point?.[0], y: r.point?.[1], diff }[k] ?? r[k] ?? "—";
      if (k === "status")
        cell.className = r.error
          ? "bad"
          : r.status === "Проверено"
            ? "good"
            : "";
    }
  }
  $("page").textContent =
    page +
    1 +
    " / " +
    Math.max(1, Math.ceil(ids.length / 60)) +
    " · " +
    ids.length +
    " фото";
  count();
}
function count() {
  $("selected").textContent = "Выбрано " + selected.size;
}
function edit(i) {
  editing = i;
  let r = rows[i];
  $("filename").textContent = r.name;
  $("image").removeAttribute("src");
  thumb(i, $("image"));
  $("detail").textContent = [
    r.path,
    r.resolution,
    r.old,
    r.lat != null ? r.lat + ", " + r.lon : "Без GPS",
    r.out,
    r.error,
  ]
    .filter(Boolean)
    .join("\n");
  $("latitude").value = r.point?.[1] ?? "";
  $("longitude").value = r.point?.[0] ?? "";
  $("stamp").value = r.stamp?.slice(0, 19) || "";
  document.querySelector("dialog").showModal();
}
$("close").onclick = () => document.querySelector("dialog").close();
$("deletePoint").onclick = () => {
  $("latitude").value = $("longitude").value = "";
};
$("apply").onclick = async () => {
  let x = $("longitude").value,
    y = $("latitude").value;
  if (!!x !== !!y) return alert("Укажите обе координаты");
  try {
    rows = await task("edit", {
      id: editing,
      point: x ? [+x, +y] : null,
      stamp: $("stamp").value,
    });
    $("close").click();
    refresh();
  } catch (e) {
    alert(e.message);
  }
};
$("focusMap").onclick = () => {
  $("close").click();
  selected = new Set([editing]);
  show(2);
  requestAnimationFrame(() => {
    if (rows[editing].point)
      map.setView([...rows[editing].point].reverse(), 16);
  });
};
async function importPaths(paths, kind = "files") {
  if (current === 10 && photoDirty && !confirm("Добавить файлы и сбросить неприменённые правки?")) return;
  if (working) return notify("Дождитесь завершения операции");
  $("stopImport").hidden = false;
  let result;
  try {
    result = await task("import", { paths, kind, summary: true });
  } finally {
    $("stopImport").hidden = true;
  }
  if (!result) return;
  const {stats} = result;
  rows = result.rows;
  photoDirty = false;
  $("filter").value = $("state").value = "";
  page = 0;
  $("importInfo").textContent = (stats.cancelled ? "Импорт остановлен. " : "") +
    "Добавлено " + stats.added + " · Уже в проекте " + stats.duplicates +
    " · Других файлов " + stats.skipped + " · Ошибок " + stats.errors;
  $("importIssues").hidden = !stats.errors;
  $("importIssues").querySelector("p").textContent = stats.examples.join("\n");
  show(1);
  refresh(false);
}
$("files").onclick = () => importPaths(null);
$("folder").onclick = () => importPaths(null, "folder");
$("remove").onclick = async () => {
  if (selected.size) {
    rows = await task("remove", { ids: [...selected] });
    selected.clear();
    refresh();
  }
};
$("all").onclick = () => {
  selected = new Set(visible());
  table();
};
$("none").onclick = () => {
  selected.clear();
  table();
};
$("filter").oninput = $("state").onchange = () => {
  page = 0;
  table();
};
$("back").onclick = () => {
  page--;
  table();
};
$("next").onclick = () => {
  page++;
  table();
};
async function plan(op, all = false) {
  let ids = ordered().filter((i) => all || !selected.size || selected.has(i));
  let c = config();
  if (op !== "plan" && selected.size) c.seed = "";
  rows = await task(op, { ids, c });
  show(4);
  refresh(false);
}
$("make").onclick = () => plan("plan");
$("regen").onclick = () => plan("plan", true);
$("oneGPS").onclick = () => plan("gps");
$("oneTime").onclick = () => plan("date");
$$(".choose").forEach(
  (b) =>
    (b.onclick = async () => {
      output = (await task("folder")) || output;
      style();
      autosave();
    }),
);
$$(".open").forEach((b) => (b.onclick = () => task("open")));
async function run(retry) {
  if (
    !confirm(
      "Создать проверенные копии " +
        (retry ? "файлов с ошибками" : "всех фото (" + rows.length + ")") +
        " по текущему плану?",
    )
  )
    return;
  let r = await task("run", { retry });
  rows = r.rows;
  $("report").textContent = r.report;
  progress(r.info);
  refresh();
  notify(r.info.report_error || "Отчёт: " + r.report);
}
$("run").onclick = () => run(false);
$("retry").onclick = () => run(true);
function progress(p) {
  if (p.scanning) {
    $("status").textContent = "Импорт · " + p.done + " фото · " + p.file;
    return;
  }
  if (!p.total) return;
  $$("progress").forEach(el => el.value = p.done / p.total);
  $("progressText").textContent =
    (p.cancelled
      ? "Остановлено"
      : p.done === p.total
        ? "Завершено"
        : p.file || "Подготовка") +
    " · " +
    p.done +
    " / " +
    p.total;
  $("stats").textContent =
    "Проверено " +
    (p.ok || 0) +
    " · Ошибок " +
    (p.errors || 0) +
    " · Осталось ≈ " +
    (p.eta ?? "—") +
    " с";
  if (working) $("status").textContent = p.done + " / " + p.total;
}
$$("[data-action]").forEach(
  (b) => (b.onclick = () => api("control", { action: b.dataset.action })),
);
for (let format of ["xlsx", "csv", "json", "geojson"])
  button(
    format.toUpperCase(),
    async () => {
      $("report").textContent = await task("report", { format });
    },
    $("formats"),
  );
function local(kind, action, name) {
  return task("local", { kind, action, name });
}
async function list(kind) {
  let el = $(kind === "history" ? kind : kind + "s"),
    names = await api("local", { kind, action: "list" });
  el.replaceChildren();
  if (!names.length) el.textContent = "Пока нет записей";
  for (let name of names) {
    let div = document.createElement("div");
    div.className = "bar";
    el.append(div);
    div.append(name);
    button(
      kind === "history" ? "Открыть план" : "Загрузить",
      async () => {
        let res = await local(kind, "load", name);
        rows = res.rows;
        selected.clear();
        restore(res.c);
        refresh();
        if (kind === "template") $("template").value = name;
        if (res.info) {
          $("report").textContent = res.report;
          progress(res.info);
          alert(
            "Длительность: " +
              res.info.seconds +
              " с\nПроверено: " +
              res.info.ok +
              " из " +
              res.info.total +
              "\nОшибок: " +
              res.info.errors +
              "\n" +
              res.report,
          );
        }
        show(kind === "template" ? 2 : 4);
      },
      div,
    );
    button(
      "Удалить",
      async () => {
        if (confirm("Удалить запись «" + name + "»?")) {
          await local(kind, "delete", name);
          list(kind);
        }
      },
      div,
    );
  }
}
$("saveProject").onclick = async () => {
  await local("project", "save", $("project").value);
  notify("Проект сохранён");
  list("project");
};
$("saveTemplate").onclick = async () => {
  await local("template", "save", $("template").value);
  list("template");
};
$("saveConfig").onclick = () => task("writeJson", { kind: "config" });
$("loadConfig").onclick = async () => {
  let c = await task("readJson", { kind: "config" });
  if (c) {
    restore(c);
    refresh();
    notify("Параметры применены");
  }
};
$("outGeo").onclick = () => task("writeJson", { kind: "zones" });
$("inGeo").onclick = async () => {
  let a = await task("readJson", { kind: "zones" });
  if (a) {
    zones = a;
    changed();
    fit();
  }
};
$("clear").onclick = async () => {
  await task("cache");
  notify("Кэш очищен");
};
$("find").onclick = async () => {
  let q = $("query").value.trim(),
    v = q.split(/[,; ]+/).map(Number);
  let [y, x] =
    v.length === 2 && v.every(Number.isFinite)
      ? v
      : await task("search", { query: q });
  map.setView([y, x], 13);
};
$("fit").onclick = () => fit();
async function mapScreen(enabled) {
  if (enabled && current !== 2) return;
  closeCoach();
  $("mapFrame").classList.toggle("expanded", enabled);
  $("leaveMap").hidden = !enabled;
  const state = await api("mapScreen", {enabled});
  requestAnimationFrame(() => {
    map.invalidateSize({pan: false});
    (enabled ? $("leaveMap") : $("full")).focus({preventScroll:true});
  });
  return state;
}
function mapKey(key) {
  const dialog = document.querySelector("dialog[open]");
  if (dialog) {
    if (key === "Esc") dialog.close();
    return;
  }
  if (key === "Esc" && targetTip) return finishCoach();
  const expanded = $("mapFrame").classList.contains("expanded");
  if (expanded || (key === "F11" && current === 2)) mapScreen(!expanded);
}
$("full").onclick = () => mapScreen(true);
$("leaveMap").onclick = () => mapScreen(false);
document.addEventListener("keydown", e => {
  if (!e.repeat && (e.key === "Escape" || e.key === "F11") && !targetTip && current === 2) {
    e.preventDefault();
    mapKey(e.key === "Escape" ? "Esc" : "F11");
  }
}, true);
async function init() {
  for (let [i, name] of [
    "Главная",
    "Фотографии",
    "Геолокация",
    "Дата и время",
    "Предпросмотр",
    "Обработка",
    "Отчёты",
    "История",
    "Шаблоны",
    "Настройки",
    "Редактор фото",
  ].entries()) {
    let b = button(name, () => show(i), document.querySelector("nav")),
      icon = document.createElement("b");
    icon.textContent = ["⌂", "▧", "⌖", "◷", "◉", "▷", "▤", "↺", "▦", "⚙", "◩"][i];
    b.dataset.step = i;
    b.prepend(icon);
    if (i === 10) document.querySelectorAll("nav button")[1].after(b);
  }
  $$("[data-go]").forEach((b) => (b.onclick = () => show(+b.dataset.go)));
  $("from").value = $("to").value = new Date().toLocaleDateString("sv-SE");
  $("days").innerHTML = "Пн Вт Ср Чт Пт Сб Вс"
    .split(" ")
    .map((d) => '<label><input type="checkbox" checked>' + d + "</label>")
    .join("");
  let res = await api("init");
  rows = res.rows;
  $("timezones").replaceChildren(...res.tz.map((t) => new Option(t, t)));
  $("home").textContent = res.home;
  restore(res.c);
  style();
  setupMap();
  initEditor();
  initCoach(res.hints);
  ready = true;
  show(0);
  refresh();
  $("status").textContent = "Готово";
  document.onchange = (e) => {
    if (e.target.matches("[data-c],#days input")) {
      style();
      autosave();
      if (e.target.id === "tiles") mapReset();
    }
  };
  for (let i = 0; i < 24; i++) {
    let el = document.createElementNS("http://www.w3.org/2000/svg", "path");
    el.setAttribute(
      "d",
      "M200 25 C280 -10 320 60 290 120 S260 240 180 230 S30 190 90 125 S120 60 200 25 Z",
    );
    el.setAttribute(
      "style",
      "fill:none;stroke:#a8aaff;opacity:.38;transform-origin:190px 130px;transform:rotate(" +
        i * 3 +
        "deg) scale(" +
        (0.27 + i * 0.074) +
        ")",
    );
    $("relief").append(el);
  }
  if (res.hints) startCoach();
  document.body.dataset.ready = "yes";
}
new QWebChannel(qt.webChannelTransport, (channel) => {
  bridge = channel.objects.studio;
  bridge.result.connect((i, raw) => {
    let p = pending.get(i);
    pending.delete(i);
    let obj = JSON.parse(raw);
    obj.error ? p.reject(Error(obj.error)) : p.resolve(obj.value);
  });
  bridge.dropped.connect((raw) => importPaths(JSON.parse(raw)));
  bridge.progress.connect((raw) => progress(JSON.parse(raw)));
  init();
});
