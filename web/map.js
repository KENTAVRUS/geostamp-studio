let map, layer, markers, tiles, areaRequest = 0;
function setupMap() {
  Object.assign(L.drawLocal.draw.toolbar.buttons, {
    polygon: "Полигон",
    rectangle: "Прямоугольник",
    circle: "Круг",
  });
  Object.assign(L.drawLocal.edit.toolbar.buttons, {
    edit: "Изменить границы",
    remove: "Удалить области",
  });
  L.drawLocal.draw.toolbar.finish.text = "Замкнуть";
  L.drawLocal.draw.toolbar.actions.text = "Отмена";
  L.drawLocal.draw.toolbar.undo.text = "Назад";
  L.drawLocal.edit.toolbar.actions.save.text = "Сохранить";
  L.drawLocal.edit.toolbar.actions.cancel.text = "Отмена";
  L.drawLocal.edit.toolbar.actions.clearAll.text = "Удалить всё";
  Object.assign(L.drawLocal.draw.handlers.polygon.tooltip, {
    start: "Отметьте первую вершину",
    cont: "Добавьте следующую вершину",
    end: "Нажмите на первую точку для завершения",
  });
  map = L.map("map", { preferCanvas: true }).setView([55.75, 37.62], 10);
  layer = L.featureGroup().addTo(map);
  markers = L.layerGroup().addTo(map);
  map.addControl(
    new L.Control.Draw({
      edit: { featureGroup: layer },
      draw: {
        marker: false,
        circlemarker: false,
        polyline: false,
        polygon: { allowIntersection: false },
      },
    }),
  );
  map.on("draw:created", (e) => {
    let f = e.layer.toGeoJSON(9);
    if (e.layerType === "circle") {
      let { lng, lat } = e.layer.getLatLng(),
        r = e.layer.getRadius();
      let ring = Array.from({ length: 96 }, (_, i) => [
        lng +
          (r * Math.cos((i * Math.PI) / 48)) /
            111195 /
            Math.cos((lat * Math.PI) / 180),
        lat + (r * Math.sin((i * Math.PI) / 48)) / 111195,
      ]);
      f.geometry = { type: "Polygon", coordinates: [[...ring, ring[0]]] };
    }
    f.properties = {
      name: "Зона " + (zones.length + 1),
      exclude: $("exclude").checked,
    };
    zones.push(f);
    changed();
  });
  map.on("draw:edited draw:deleted", () => {
    zones = layer.toGeoJSON(9).features;
    changed();
  });
  map.on(
    "mousemove",
    (e) =>
      ($("coords").textContent =
        e.latlng.lat.toFixed(5) +
        ", " +
        e.latlng.lng.toFixed(5) +
        " · z" +
        map.getZoom()),
  );
  new ResizeObserver(() => map.invalidateSize()).observe($("map"));
  mapReset();
}
function changed() {
  mapReset();
  areas();
  autosave();
}
function mapReset() {
  let source =
    $("tiles").value || "https://tile.openstreetmap.org/{z}/{x}/{y}.png";
  if (
    $("tiles").value &&
    !/^http:\/\/(localhost|127\.0\.0\.1)(:\d+)?\/[a-zA-Z0-9._/{}-]+$/.test(
      source,
    )
  )
  {
    notify("Проверьте адрес XYZ. Пример — http://localhost:8080/{z}/{x}/{y}.png");
    if (tiles) tiles.remove();
    tiles = null;
    source = "";
  }
  if (source && (!tiles || tiles._url !== source)) {
    if (tiles) tiles.remove();
    tiles = L.tileLayer(source, {
      attribution:
        '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>',
      maxZoom: 19,
    });
    tiles
      .on("tileerror", () => ($("tileError").textContent = "Карта недоступна"))
      .on("tileload", () => ($("tileError").textContent = ""))
      .addTo(map);
  }
  layer.clearLayers();
  for (let f of zones)
    L.geoJSON(f, {
      style: { color: f.properties?.exclude ? "#ef4444" : "#6366f1" },
    }).eachLayer((l) => layer.addLayer(l));
  mapRefresh();
}
function mapRefresh() {
  map.invalidateSize();
  markers.clearLayers();
  rows.forEach((r, i) => {
    if (r.point)
      L.circleMarker([...r.point].reverse(), {
        radius: selected.has(i) ? 8 : 5,
        color: selected.has(i) ? "#f59e0b" : "#27239a",
        fillOpacity: 1,
        weight: 2,
      })
        .on("click", () => edit(i))
        .addTo(markers);
  });
}
function fit() {
  let list = rows.filter((r) => r.point).map((r) => r.point);
  if (!list.length) list = zones.flatMap((f) => f.geometry.coordinates[0]);
  if (list.length)
    map.fitBounds(
      list.map(([x, y]) => [y, x]),
      { padding: [24, 24], maxZoom: 17 },
    );
}
async function areas() {
  const request = ++areaRequest;
  $("areas").replaceChildren();
  zones.forEach((f, i) =>
    button(
      (f.properties?.exclude ? "− " : "") +
        (f.properties?.name || "Зона " + (i + 1)) +
        " ×",
      () => {
        zones.splice(i, 1);
        changed();
      },
      $("areas"),
    ),
  );
  let sizes = await api("areas", { c: config() });
  if (request !== areaRequest) return;
  $$("#areas button").forEach(
    (b, i) =>
      (b.textContent =
        b.textContent.slice(0, -1) + "· " + sizes[i].toFixed(3) + " км² ×"),
  );
}
