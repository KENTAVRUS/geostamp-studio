import json
import time
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo, available_timezones

from . import dates, geo, metadata, reports
from .batch import Batch
from .storage import Store


class Studio:
    def __init__(self, home):
        self.home = home
        self.db = Store(home / "studio.db")
        self.job = Batch()
        self.rows = []
        self.progress = lambda p: None
        self.last = 0
        self.searches = {}

    def areas(self, c):
        return [
            geo.transform(geo.project, p).area / 1e6
            for _, _, p in geo.regions(c["zones"])
        ]

    def report(self, c, fmt):
        if fmt not in ["csv", "xlsx", "json", "geojson"]:
            raise ValueError("Недопустимый формат")
        dest = Path(c["output"]) if c["output"] else self.home / "Reports"
        dest.mkdir(parents=True, exist_ok=True)
        file = dest / (datetime.now().strftime("GeoStamp_%Y%m%d_%H%M%S_%f.") + fmt)
        reports.export(file, self.rows, c)
        return str(file)

    def run(self, op, d):
        c = d.get("c", {})
        rows = self.rows
        db = self.db
        if op == "init":
            saved = db.load("auto", "last") or {}
            self.rows = saved.get("rows", [])
            return dict(
                hints=db.load("preferences", "hints") is not False,
                rows=self.rows,
                c=saved.get("c"),
                tz=sorted(available_timezones()),
                home=str(self.home),
            )
        if op == "hints":
            db.save("preferences", "hints", bool(d["enabled"]))
            return True
        if op == "photoPreview":
            return metadata.preview(rows[d["id"]]["path"], d["values"])
        if op in ("adjust", "photoExport"):
            subset = [rows[i] for i in dict.fromkeys(d["ids"])]
            if not subset:
                raise ValueError("Сначала выберите фото")
            values = metadata.recipe(d["values"]) if d["values"] is not None else None
            if op == "photoExport":
                if not values:
                    raise ValueError("Задайте параметры")
                copies = [dict(r, adjustments=values, processed=None, error="") for r in subset]
                info = self.job.run(copies, dict(c, save="flat"), self.progress, photo_only=True)
                info["failures"] = [r["name"] + " · " + r["error"] for r in copies
                                    if r.get("error") and r.get("processed")]
                return info
            for r in subset:
                if values:
                    r["adjustments"] = values
                else:
                    r.pop("adjustments", None)
                if r.get("out") or r.get("processed"):
                    reset(r)
            return rows
        if op == "search":
            q = d["query"].strip()
            if q in self.searches:
                return self.searches[q]
            if not q or time.monotonic() - self.last < 1.2:
                raise ValueError("Введите название и повторите через секунду")
            self.last = time.monotonic()
            url = (
                "https://nominatim.openstreetmap.org/search?format=json&limit=1&q="
                + urllib.parse.quote(q)
            )
            with urllib.request.urlopen(
                urllib.request.Request(
                    url,
                    headers={"User-Agent": "GeoStampStudio/0.2 (Windows desktop map)"},
                ),
                timeout=10,
            ) as f:
                found = json.load(f)
            if not found:
                raise ValueError("Место не найдено")
            self.searches[q] = [float(found[0]["lat"]), float(found[0]["lon"])]
            return self.searches[q]
        if op == "import":
            seen = {Path(r["path"]) for r in rows}
            todo = []
            for name in d["paths"]:
                p = Path(name)
                for file in (
                    (p.rglob("*") if c["recursive"] else p.glob("*"))
                    if p.is_dir()
                    else [p]
                ):
                    if (
                        file.suffix.lower() in metadata.EXT
                        and file not in seen
                        and file.is_file()
                    ):
                        seen.add(file)
                        todo.append((file, p if p.is_dir() else p.parent))
            for i in range(0, len(todo), 64):
                if self.job.stop.is_set():
                    break
                self.progress(dict(file=todo[i][0].name, total=len(todo), done=i))
                rows.extend(metadata.inspect_many(todo[i : i + 64]))
            return rows
        if op == "remove":
            ids = set(d["ids"])
            self.rows = [r for i, r in enumerate(rows) if i not in ids]
            return self.rows
        if op == "areas":
            return self.areas(c)
        if op in ("plan", "gps", "date"):
            ids = d["ids"] or list(range(len(rows)))
            if not ids:
                raise ValueError("Добавьте фотографии")
            subset = [rows[i] for i in ids]
            others = [rows[i] for i in set(range(len(rows))) - set(ids)]
            if op != "date":
                points = geo.generate(
                    len(ids),
                    c,
                    [r["point"] for r in others if r.get("point")],
                    self.job.stop.is_set,
                )
            if op != "gps":
                stamps = dates.schedule(subset, c, [r.get("stamp") for r in others])
            for i, r in enumerate(subset):
                if op != "date":
                    r["point"], r["zone"] = points[i]
                if op != "gps":
                    r["stamp"] = stamps[i]
                reset(r)
            return rows
        if op == "edit":
            r = rows[d["id"]]
            point = d["point"]
            if point:
                x, y = point
                if not (-180 <= x <= 180 and -90 <= y <= 90):
                    raise ValueError("Неверные координаты")
                if any(
                    other is not r
                    and other.get("point")
                    and geo.distance(point, other["point"]) < max(0.001, c["space"])
                    for other in rows
                ):
                    raise ValueError("Точка слишком близко к другой")
            stamp = d.get("stamp")
            if stamp:
                dt = datetime.fromisoformat(stamp)
                if not dt.tzinfo:
                    dt = dt.replace(tzinfo=ZoneInfo(c["tz"]))
                stamp = dt.isoformat(timespec="seconds")
                if any(
                    o is not r
                    and o.get("stamp")
                    and abs((dt - datetime.fromisoformat(o["stamp"])).total_seconds())
                    < max(int(c["unique"]), c["interval"])
                    for o in rows
                ):
                    raise ValueError("Конфликт времени")
            r.update(point=point, stamp=stamp, zone="Вручную" if point else "")
            reset(r)
            return rows
        if op == "run":
            selected = [
                r for r in rows if not d.get("retry") or r["status"] == "Ошибка"
            ]
            started = datetime.now().astimezone().isoformat(timespec="seconds")
            info = self.job.run(selected, c, self.progress)
            report = ""
            try:
                report = self.report(c, c["format"])
            except Exception as e:
                info["report_error"] = str(e)
            db.save(
                "history",
                started + " · " + c["project"],
                dict(c=c, rows=rows, info=info, report=report),
            )
            db.save("auto", "last", dict(c=c, rows=rows if c["auto"] else []))
            return dict(rows=rows, info=info, report=report)
        if op == "report":
            return self.report(c, d["format"])
        if op == "cache":
            metadata.thumb.cache_clear()
            return
        if op == "auto":
            db.save("auto", "last", dict(c=c, rows=rows if c["auto"] else []))
            return
        if op == "local":
            kind, name = d["kind"], d.get("name", "").strip()
            match d["action"]:
                case "list":
                    return db.names(kind)
                case "load":
                    saved = db.load(kind, name)
                    if "rows" in saved:
                        self.rows = saved["rows"]
                    return dict(saved, rows=self.rows)
                case "delete":
                    db.delete(kind, name)
                case "save":
                    if not name:
                        raise ValueError("Введите название")
                    db.save(
                        kind,
                        name,
                        dict(c=c, rows=rows) if kind == "project" else dict(c=c),
                    )
            return db.names(kind)
        if op == "readJson":
            obj = json.loads(Path(d["file"]).read_text("utf-8-sig"))
            if d["kind"] == "zones":
                zones = obj.get("features", [obj])
                self.areas(dict(zones=zones))
                return zones
            self.areas(obj)
            obj.pop("output", None)
            return obj
        if op == "writeJson":
            value = (
                dict(type="FeatureCollection", features=c["zones"])
                if d["kind"] == "zones"
                else c
            )
            Path(d["file"]).write_text(
                json.dumps(value, ensure_ascii=False, indent=2), encoding="utf8"
            )
            return True
        raise ValueError("Неизвестная команда")


def reset(r):
    r.update(status="План", error="")
    for k in ("out", "processed"):
        r.pop(k, None)
