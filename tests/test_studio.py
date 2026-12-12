import json
import unittest
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from openpyxl import load_workbook
from PIL import Image

from app import dates, geo, metadata, reports
from app.batch import Batch
from app.storage import Store
from app.studio import Studio


def feature(points, exclude=False):
    return dict(
        type="Feature",
        properties=dict(exclude=exclude),
        geometry=dict(type="Polygon", coordinates=[points + [points[0]]]),
    )


simple = feature([[37, 55], [37, 56], [38, 56], [38, 55]])
other = feature([[38, 55], [38, 56], [39, 56], [39, 55]])
complex_zone = feature(
    [[37, 55], [37, 56], [37.4, 56], [37.4, 55.4], [38, 55.4], [38, 55]]
)
hole = feature([[37.1, 55.1], [37.1, 55.8], [37.9, 55.8], [37.9, 55.1]], True)
C = dict(
    project="Проект",
    zones=[simple],
    space=0,
    margin=0,
    seed="seed",
    precision=6,
    distribution="area",
    tz="Europe/Moscow",
    to="2026-01-02",
    begin="23:30",
    end="01:20",
    days=list(range(7)),
    unique=True,
    mode="sequence",
    interval=60,
    workers=2,
    save="flat",
    auto=True,
    format="xlsx",
    recursive=True,
)
C["from"] = "2026-01-02"


class Algorithms(unittest.TestCase):
    def test_simple(self):
        for p, _ in geo.generate(100, C):
            self.assertTrue(geo.contains_xy(geo.shape(simple["geometry"]), *p))

    def test_complex(self):
        for (x, y), _ in geo.generate(100, dict(C, zones=[complex_zone])):
            self.assertTrue(x < 37.4 or y < 55.4)

    def test_multiple(self):
        result = geo.generate(100, dict(C, zones=[simple, other], distribution="equal"))
        self.assertEqual(sum(p[0] < 38 for p, _ in result), 50)

    def test_hole(self):
        for p, _ in geo.generate(100, dict(C, zones=[simple, hole])):
            self.assertFalse(geo.contains_xy(geo.shape(hole["geometry"]), *p))

    def test_spacing(self):
        result = geo.generate(100, dict(C, space=1000, margin=100))
        for i, (p, _) in enumerate(result):
            for q, _ in result[:i]:
                self.assertGreaterEqual(geo.distance(p, q), 1000)

    def test_seed(self):
        self.assertEqual(geo.generate(25, C), geo.generate(25, C))

    def test_impossible(self):
        with self.assertRaises(ValueError):
            geo.generate(2, dict(C, space=500000))

    def test_midnight(self):
        values = dates.schedule([{}] * 50, C)
        self.assertEqual(values[30], "2026-01-03T00:00:00+03:00")

    def test_timezone(self):
        self.assertTrue(
            dates.schedule([{}], dict(C, tz="Asia/Tokyo"))[0].endswith("+09:00")
        )

    def test_ranges(self):
        for mode in ("random", "uniform", "sequence"):
            values = sorted(
                map(
                    datetime.fromisoformat,
                    dates.schedule([{}] * 50, dict(C, mode=mode)),
                )
            )
            self.assertGreaterEqual(values[0].isoformat(), "2026-01-02T23:30:00+03:00")
            self.assertLessEqual(values[-1].isoformat(), "2026-01-03T01:20:00+03:00")
            self.assertTrue(
                all((b - a).total_seconds() >= 60 for a, b in zip(values, values[1:]))
            )
        with self.assertRaises(ValueError):
            dates.schedule([{}] * 500, C)

    def test_ten_thousand(self):
        points = geo.generate(10000, C)
        self.assertEqual(len(set(p for p, _ in points)), 10000)
        stamps = dates.schedule(
            [{}] * 10000, dict(C, mode="random", interval=1, to="2026-01-10")
        )
        self.assertEqual(len(set(stamps)), 10000)


class Files(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src = self.root / "ёжик.jpg"
        Image.new("RGB", (64, 64), "red").save(self.src)
        self.r = dict(
            metadata.inspect(self.src),
            point=[-32.123456, -55.01234],
            stamp="2026-01-02T01:02:03+03:00",
        )
        self.c = dict(C, output=str(self.root))

    def test_write(self):
        for ext in ["jpg", "png", "webp", "tiff", "heic"]:
            with self.subTest(ext=ext):
                p = self.src.with_suffix("." + ext)
                if ext != "jpg":
                    Image.new("RGB", (64, 64), "red").save(
                        p, format="HEIF" if ext == "heic" else None
                    )
                before = p.read_bytes()
                dest = Path(metadata.write(dict(self.r, path=str(p)), self.root))
                d = metadata.read(dest)
                self.assertEqual(d["GPSDateStamp"], "2026:01:01")
                self.assertEqual(d["GPSTimeStamp"], "22:02:03")
                self.assertNotIn("Description", d)
                self.assertNotIn(metadata.MARK.encode(), dest.read_bytes())
                self.assertEqual(d["DateTimeOriginal"], "2026:01:02 01:02:03")
                self.assertAlmostEqual(d["GPSLatitude"], self.r["point"][1])
                self.assertAlmostEqual(d["GPSLongitude"], self.r["point"][0])
                self.assertEqual(before, p.read_bytes())
                with Image.open(dest) as im, Image.open(p) as src:
                    self.assertEqual(im.tobytes(), src.tobytes())

    def test_existing(self):
        metadata.run(
            "-overwrite_original",
            "-EXIF:Artist=Author",
            "-XMP-dc:Description=Test",
            self.src,
        )
        d = metadata.read(Path(metadata.write(self.r, self.root)))
        self.assertEqual(d["Artist"], "Author")
        self.assertEqual("Test", d["Description"])

    def test_note_opt_in_and_reprocess(self):
        marked = Path(metadata.write(self.r, self.root, include_note=True))
        before = marked.read_bytes()
        self.assertEqual(metadata.read(marked)["Description"], metadata.MARK)
        clean = Path(metadata.write(dict(self.r, path=str(marked)), self.root))
        self.assertNotIn("Description", metadata.read(clean))
        self.assertEqual(marked.read_bytes(), before)

    def test_keep_caption_and_translation(self):
        text = "Лес | Снимок 1\nВторая строка"
        metadata.run(
            "-overwrite_original",
            "-XMP-dc:Description-en=Forest",
            self.src,
            description=metadata.MARK + " | " + text,
        )
        self.assertEqual(metadata.read(self.src)["Description"], metadata.MARK + " | " + text)
        dest = Path(metadata.write(self.r, self.root))
        self.assertEqual(metadata.read(dest)["Description"], text)
        self.assertEqual(metadata.run("-b", "-XMP-dc:Description-en", dest), b"Forest")

    def test_author_text_is_not_a_prefix(self):
        text = "Quote: " + metadata.MARK
        self.assertEqual(metadata.description_for_copy(text, False), text)

    def test_batch_note_option(self):
        self.assertEqual(Batch().run([self.r], dict(self.c, includeNote=True))["ok"], 1)
        self.assertEqual(metadata.read(Path(self.r["out"]))["Description"], metadata.MARK)

    def test_reports(self):
        for ext in ["xlsx", "csv", "json", "geojson"]:
            p = self.root / ("report." + ext)
            reports.export(p, [self.r], C)
            if ext == "xlsx":
                wb = load_workbook(p)
                self.assertEqual(len(wb.sheetnames), 5)
                self.assertTrue(wb.worksheets[1]["R2"].hyperlink)
                wb.close()
            elif ext == "csv":
                self.assertTrue(p.read_bytes().startswith(b"\xef\xbb\xbf"))
            else:
                self.assertTrue(json.loads(p.read_text("utf8")))

    def test_cancel(self):
        b = Batch()
        b.cancel()
        self.assertEqual(b.run([self.r], self.c)["done"], 0)
        self.assertFalse(list(self.root.glob("*_geo*")))

    def test_batch(self):
        self.assertEqual(Batch().run([self.r, dict(self.r)], self.c)["ok"], 2)
        self.assertEqual(len(list(self.root.glob("*_geo*"))), 2)

    def test_store(self):
        path = self.root / "test.db"
        Store(path).save("project", "тест", [self.r])
        self.assertEqual(Store(path).load("project", "тест"), [self.r])

    def test_workflow(self):
        s = Studio(self.root)
        d = dict(c=self.c, paths=[str(self.root)], ids=[])
        s.run("import", d)
        s.run("plan", d)
        res = s.run("run", d)
        self.assertEqual(res["info"]["ok"], 1)
        self.assertNotIn("Description", metadata.read(Path(res["rows"][0]["out"])))
        self.assertTrue(Path(res["report"]).exists())
        self.assertEqual(len(s.db.names("history")), 1)
        self.assertEqual(
            Studio(self.root).run("init", {})["rows"][0]["status"], "Проверено"
        )
