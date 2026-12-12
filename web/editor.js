let photoDirty = false, proofTimer, proofVersion = 0, rendering = false;
const defaults = { mirror: false, strip: false, edge: 0 };

function initEditor() {
  function field(group, id, label, min, max, initial) {
    defaults[id] = initial;
    const line = document.createElement("label");
    const slider = document.createElement("input");
    Object.assign(slider, { id, type: group === "crop" ? "number" : "range", min, max, value: initial });
    line.append(label, slider);
    if (slider.type === "range") {
      const meter = document.createElement("output");
      meter.htmlFor.add(id);
      line.append(meter);
    }
    $(group).append(line);
  }
  field("geometry", "rotation", "Поворот °", -180, 180, 0);
  for (const [k, label] of Object.entries({left:"Слева", right:"Справа", top:"Сверху", bottom:"Снизу"}))
    field("crop", k, label, 0, 49, 0);
  field("colors", "brightness", "Яркость", 0, 200, 100);
  field("colors", "contrast", "Контраст", 0, 200, 100);
  field("colors", "saturation", "Насыщенность", 0, 200, 100);
  field("colors", "warmth", "Теплота", -50, 50, 0);
  field("compression", "quality", "Качество", 1, 100, 92);
  $("controls").oninput = () => { $("before").checked = false; photoDirty = true; queueProof(); };
  $("resetPhoto").onclick = () => { setValues(defaults); photoDirty = true; };
  $("before").onchange = queueProof;
  $("sample").onchange = () => {
    const i = +$("sample").value;
    if ($("scope").value === "single") {
      if (photoDirty && !confirm("Загрузить настройки другого фото и сбросить неприменённые правки?")) {
        $("sample").value = $("sample").dataset.previous;
        return;
      }
      loadPhoto(i);
    } else {
      $("sample").dataset.previous = i;
      queueProof();
    }
  };
  $("scope").onchange = () => {
    if ($("scope").value === "selected" && !selected.has(+$("sample").value)) {
      $("sample").value = $("sample").dataset.previous = [...selected][0];
    }
    restrictSample();
    queueProof();
  };
  $("applyPhoto").onclick = () => commitPhoto(false);
  $("undoPhoto").onclick = () => commitPhoto(true);
  $("exportPhoto").onclick = exportPhoto;
}

function restrictSample() {
  for (const opt of $("sample").options)
    opt.disabled = $("scope").value === "selected" && !selected.has(+opt.value);
}

function openEditor() {
  $("sample").replaceChildren(...rows.map((r,i) => new Option(r.name, i)));
  $("scope").replaceChildren(new Option("Только этот снимок", "single"),
    new Option("Отмеченные · " + selected.size, "selected"),
    new Option("Вся серия · " + rows.length, "all"));
  $("scope").options[1].disabled = !selected.size;
  $("photoResult").textContent = "";
  for (const el of $$("#photoActions button,#before,#sample,#scope,#controls input"))
    el.disabled = !rows.length;
  loadPhoto([...selected][0] ?? 0);
  if (selected.size > 1) $("scope").value = "selected";
  restrictSample();
}

function loadPhoto(i) {
  $("scope").value = "single";
  restrictSample();
  $("sample").value = $("sample").dataset.previous = i;
  photoDirty = false;
  setValues(rows[i]?.adjustments || defaults);
}

function setValues(values) {
  for (const [key, val] of Object.entries({...defaults, ...values}))
    $(key)[$(key).type === "checkbox" ? "checked" : "value"] = val;
  $("before").checked = false;
  queueProof();
}

function photoValues() {
  const values = {};
  for (const key of Object.keys(defaults)) {
    const el = $(key);
    if (!el.checkValidity() || el.value === "") throw Error("Проверьте размер и поля кадрирования");
    values[key] = el.type === "checkbox" ? el.checked : +el.value;
  }
  return values;
}

function queueProof() {
  for (const meter of $$("#controls output")) meter.value = $(meter.htmlFor[0]).value;
  clearTimeout(proofTimer);
  proofVersion++;
  $("proof").hidden = !rows.length;
  $("emptyPhoto").hidden = !!rows.length;
  $("photoState").textContent = rows.length ? "Обновление…" : "";
  if (rows.length) proofTimer = setTimeout(drawProof, 160);
}

async function drawProof() {
  if (rendering || current !== 10 || !rows.length) return;
  const version = proofVersion;
  rendering = true;
  try {
    const id = +$("sample").value, before = $("before").checked;
    const url = await api("photoPreview", {id, values: before ? defaults : photoValues()});
    if (version !== proofVersion) return;
    $("proof").src = url;
    $("proof").hidden = false;
    $("photoState").textContent = before ? "Исходный кадр" : photoDirty ? "Предпросмотр · черновик" :
      rows[id].adjustments ? "Правки в проекте" : "Предпросмотр JPEG";
  } catch (e) {
    $("proof").hidden = true;
    $("photoState").textContent = e.message;
  } finally {
    rendering = false;
    if (version !== proofVersion) queueProof();
  }
}

function photoIds() {
  return $("scope").value === "all" ? ordered() :
    $("scope").value === "selected" ? [...selected] : [+$("sample").value];
}

async function commitPhoto(clear) {
  const ids = photoIds();
  if ((clear || ids.length > 1) && !confirm((clear ? "Убрать правки" : "Заменить настройки редактора") + " для фото: " + ids.length + "?")) return;
  rows = await task("adjust", {ids, values: clear ? null : photoValues()});
  photoDirty = false;
  $("before").checked = false;
  if (clear) setValues(defaults);
  else queueProof();
  refresh();
  $("photoResult").textContent = (clear ? "Правки сняты" : "Применено в проекте") + " · " + ids.length;
}

async function exportPhoto() {
  const ids = photoIds(), values = photoValues();
  const folder = await task("folder");
  if (!folder) return;
  $("photoProgress").hidden = false;
  $("photoResult").textContent = "Создание копий…";
  try {
    const info = await task("photoExport", {ids, values, c:{...config(),output:folder}});
    $("photoResult").textContent = (info.cancelled ? "Остановлено · " : "") +
      "Сохранено " + info.ok + " из " + info.total + " · " + folder + "\n" + info.failures.slice(0,5).join("\n");
    if (info.ok === info.total && JSON.stringify(values) === JSON.stringify(photoValues())) photoDirty = false;
  } catch (e) {
    $("photoResult").textContent = e.message;
  } finally {
    $("photoProgress").hidden = true;
  }
}
