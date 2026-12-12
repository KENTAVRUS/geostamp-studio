import tempfile
import unittest
from pathlib import Path

from PIL import Image

from app import metadata
from app.studio import Studio


class EditorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src = self.root / "лист.png"
        im = Image.new("RGB", (100, 60), (40, 80, 120))
        im.putpixel((0, 0), (255, 0, 0))
        im.save(self.src)

    def test_geometry_and_color(self):
        render = lambda **values: metadata.render(self.src, values)
        self.assertEqual(render(mirror=True).getpixel((99, 0)), (255, 0, 0))
        self.assertEqual(render(rotation=90, left=10, right=10, top=20, bottom=20, edge=30).size, (24, 30))
        self.assertEqual(render(warmth=20).getpixel((1, 1)), (60, 80, 100))
        self.assertEqual(render(brightness=50).getpixel((1, 1)), (20, 40, 60))
        self.assertEqual(len(set(render(saturation=0).getpixel((1, 1)))), 1)
        self.assertEqual(len(set(render(contrast=0).get_flattened_data())), 1)
        with self.assertRaises(ValueError):
            render(edge=16001)

    def test_batch_and_project(self):
        studio = Studio(self.root)
        initial = self.src.read_bytes()
        other = self.root / "лист.jpg"
        Image.new("RGB", (80, 100)).save(other)
        studio.rows = [metadata.inspect(p) for p in (self.src, other)]
        payload = dict(ids=[1], values=dict(mirror=True, edge=75, strip=True, quality=80),
                       c=dict(workers=2, output=str(self.root), auto=True))
        studio.run("adjust", payload)
        studio.run("auto", payload)
        rows = Studio(self.root).run("init", {})["rows"]
        self.assertNotIn("adjustments", rows[0])
        self.assertTrue(rows[1]["adjustments"]["mirror"])
        result = studio.run("photoExport", dict(payload, ids=[0, 1]))
        self.assertEqual(result["ok"], 2, result)
        self.assertEqual(self.src.read_bytes(), initial)
        outputs = list(self.root.glob("лист_edit*.jpg"))
        self.assertEqual(len(outputs), 2)
        for out in outputs:
            with Image.open(out) as im:
                self.assertEqual(max(im.size), 75)
                self.assertFalse(im.getexif())
        studio.run("adjust", dict(payload, values=None))
        self.assertNotIn("adjustments", studio.rows[1])

    def test_orientation_exif_and_caption(self):
        metadata.run("-overwrite_original", "-EXIF:Artist=Test", "-Orientation#=6",
                     self.src, description="Подпись")
        for strip in (True, False):
            row = dict(path=str(self.src), adjustments={"strip": strip})
            out = Path(metadata.write(row, self.root, photo_only=True))
            data = metadata.read(out)
            self.assertEqual(data.get("Artist"), None if strip else "Test")
            self.assertEqual(data["Description"], "Подпись")
            self.assertNotIn("Orientation", data)
            self.assertEqual((data["ImageWidth"], data["ImageHeight"]), (60, 100))

    def test_preferences(self):
        self.assertTrue(Studio(self.root).run("init", {})["hints"])
        for value in (False, True):
            Studio(self.root).run("hints", {"enabled": value})
            self.assertEqual(Studio(self.root).run("init", {})["hints"], value)
