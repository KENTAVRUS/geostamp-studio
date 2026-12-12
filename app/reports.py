import csv
import json
from collections import Counter

from openpyxl import Workbook
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from .geo import project, regions, transform


def safe(val):
    return (
        "'" + val
        if isinstance(val, str) and val.startswith(("=", "+", "-", "@", "\r", "\t"))
        else val
    )


def export(path, rows, c):
    data = []
    for i, r in enumerate(rows, 1):
        x, y = r.get("point") or (None, None)
        data.append(
            {
                "№": i,
                "Фото": r["name"],
                "Оригинал": r["path"],
                "Копия": r.get("out"),
                "Байт": r["size"],
                "Широта до": r.get("lat"),
                "Долгота до": r.get("lon"),
                "Новая широта": y,
                "Новая долгота": x,
                "Дата до": r.get("old"),
                "Новая дата": r.get("stamp"),
                "Часовой пояс": c["tz"],
                "Зона": r.get("zone"),
                "Статус": r["status"],
                "Ошибка": r.get("error"),
                "Синтетические данные": "Да",
                "Обработано": r.get("processed"),
                "OpenStreetMap": f"https://www.openstreetmap.org/?mlat={y}&mlon={x}#map=16/{y}/{x}"
                if x is not None
                else "",
            }
        )
    if not data:
        raise ValueError("Нет фотографий")
    if path.suffix == ".csv":
        with path.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f, delimiter=";")
            writer.writerow(data[0])
            writer.writerows([safe(v) for v in d.values()] for d in data)
    elif path.suffix in (".json", ".geojson"):
        obj = (
            data
            if path.suffix == ".json"
            else dict(
                type="FeatureCollection",
                features=[
                    dict(
                        type="Feature",
                        properties=d,
                        geometry=dict(type="Point", coordinates=r["point"])
                        if r.get("point")
                        else None,
                    )
                    for d, r in zip(data, rows)
                ],
            )
        )
        path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf8")
    else:
        wb = Workbook()
        wb.remove(wb.active)
        fills = [
            PatternFill("solid", fgColor=color)
            for color in ("373996", "EFF2FF", "FFFFFF")
        ]
        fonts = [
            Font(name="Calibri", bold=bold, color="FFFFFF" if bold else "22283A")
            for bold in (False, True)
        ]

        def sheet(title, header, lines):
            s = wb.create_sheet(title)
            s.append(list(header))
            widths = list(map(len, header))
            for line in lines:
                s.append(list(map(safe, line)))
                for j, v in enumerate(line):
                    widths[j] = max(widths[j], len(str(v)))
            for row in s:
                for cell in row:
                    first = cell.row == 1
                    cell.fill = fills[0 if first else 1 + cell.row % 2]
                    cell.font = fonts[first]
                    if cell.column == 18 and not first and cell.value:
                        cell.hyperlink = cell.value
                        cell.value = "Открыть карту"
                        cell.style = "Hyperlink"
            for j, w in enumerate(widths, 1):
                s.column_dimensions[get_column_letter(j)].width = min(
                    60, max(13, w + 4)
                )
            s.row_dimensions[1].height = 27
            s.freeze_panes = "A2"
            s.auto_filter.ref = s.dimensions
            if len(widths) > 13 and s.max_row > 1:
                for status, color in [("Ошибка", "FFCCCC"), ("Проверено", "BBF7D0")]:
                    s.conditional_formatting.add(
                        "N2:N" + str(s.max_row),
                        CellIsRule(
                            operator="equal",
                            formula=['"' + status + '"'],
                            fill=PatternFill("solid", fgColor=color),
                        ),
                    )

        sheet(
            "Сводка",
            ["Показатель", "Значение"],
            [
                ("Проект", c["project"]),
                ("Всего", len(rows)),
                *Counter(r["status"] for r in rows).items(),
            ],
        )
        sheet("Обработанные фотографии", data[0], [d.values() for d in data])
        sheet("Ошибки", data[0], [d.values() for d in data if d["Статус"] == "Ошибка"])
        sheet(
            "Настройки генерации",
            ["Параметр", "Значение"],
            [(k, str(v)) for k, v in c.items() if k != "zones"],
        )
        sheet(
            "Географические территории",
            ["Зона", "Исключена", "Площадь, км²", "GeoJSON"],
            [
                (
                    name,
                    "Да" if ex else "Нет",
                    transform(project, p).area / 1e6,
                    json.dumps(f, ensure_ascii=False),
                )
                for (name, ex, p), f in zip(regions(c["zones"]), c["zones"])
            ],
        )
        wb.save(path)
