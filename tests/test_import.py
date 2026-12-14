import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from app import metadata
from app.studio import Studio


class ImportTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder = self.root / "архив"
        self.deep = self.folder / "год" / "день"
        self.deep.mkdir(parents=True)
        self.studio = Studio(self.root)

    def scan(self, *paths, recursive=True):
        return self.studio.run("import", dict(
            paths=list(map(str, paths)), c=dict(recursive=recursive), summary=True
        ))

    def test_tree_mixed_and_duplicates(self):
        Image.new("RGB", (43, 26)).save(self.folder / "фото.JPG")
        Image.new("RGB", (43, 26)).save(self.deep / "фото.PNG")
        (self.deep / "данные.txt").write_text("no")
        (self.deep / "битый.jpg").write_bytes(b"not an image")
        flat = self.scan(self.folder, recursive=False)
        self.assertEqual(flat["stats"]["added"], 1)
        result = self.scan(self.folder, self.deep / "фото.PNG")
        self.assertEqual(result["stats"]["added"], 1)
        self.assertEqual(result["stats"]["errors"], 1)
        self.assertEqual(result["stats"]["skipped"], 1)
        self.assertEqual(result["stats"]["duplicates"], 2)
        self.assertEqual(result["rows"][1]["root"], str(self.folder))
        self.assertEqual(len(result["rows"]), 2)

    def test_formats_and_previews(self):
        for ext in ("gif", "ico", "tga", "pcx", "qoi", "jfif", "bmp",
                    "heif", "dds", "avif", "jp2", "ppm", "webp", "png", "tiff"):
            with self.subTest(ext=ext):
                path = self.deep / ("пример." + ext)
                self.assertIn("*." + ext, metadata.FILTER)
                Image.new("RGB", (64, 64), "green").save(path)
                self.assertFalse(metadata.inspect(path, info={})["error"])
                self.assertTrue(metadata.thumb(str(path)).startswith("data:image/"))
        self.assertEqual(self.scan(self.folder)["stats"]["added"], 15)

    def test_anonymous_and_mislabeled(self):
        path = self.folder / "кадр"
        Image.new("RGB", (12, 12)).save(path, "PNG")
        self.assertEqual(self.scan(self.folder)["stats"]["added"], 1)
        self.assertEqual(metadata.output_suffix(path, "PNG"), ".png")
        self.assertEqual(metadata.output_suffix(Path("wrong.png"), "JPEG"), ".jpg")

    def test_many_and_cancel(self):
        for i in range(70):
            Image.new("RGB", (5, 5)).save(self.deep / f"{i}.jpg")
        self.studio.progress = lambda p: self.studio.job.cancel() if p["done"] else None
        stats = self.scan(self.folder)["stats"]
        self.assertTrue(stats["cancelled"])
        self.assertEqual(stats["added"], 64)

    def test_raw_preview(self):
        stream = BytesIO()
        Image.new("RGB", (24, 16)).save(stream, "JPEG")
        with patch.object(metadata, "run", side_effect=[b"", stream.getvalue()]):
            with metadata.open_image("camera.nef") as im:
                self.assertEqual(im.size, (24, 16))
        with patch.object(metadata, "run", return_value=b""):
            with self.assertRaisesRegex(ValueError, "RAW"):
                metadata.open_image("camera.cr3")

    def test_animated_and_tree_export(self):
        src = self.deep / "лист.gif"
        Image.new("RGB", (20, 20), "red").save(
            src, save_all=True, append_images=[Image.new("RGB", (20, 20), "blue")]
        )
        before = src.read_bytes()
        row = self.scan(self.folder)["rows"][0]
        self.assertIn("первый кадр", row["conversion"])
        row.update(point=[30, 50], stamp="2026-01-02T03:04:05+03:00")
        out = self.root / "export"
        stats = self.studio.job.run([row], dict(output=str(out), save="tree", workers=1))
        self.assertEqual(stats["ok"], 1, row)
        dest = out / "год" / "день" / "лист_geo.jpg"
        self.assertEqual(metadata.read(dest)["GPSLatitude"], 50)
        self.assertEqual(before, src.read_bytes())
        with Image.open(dest) as im:
            self.assertGreater(im.getpixel((1, 1))[0], 240)
