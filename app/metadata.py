import base64
import json
import os
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone
from functools import lru_cache
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps
from pillow_heif import register_heif_opener

register_heif_opener()
ROOT = Path(__file__).resolve().parents[1]
TOOL = (
    ROOT
    / "node_modules"
    / (
        "exiftool-vendored.exe/bin/exiftool.exe"
        if os.name == "nt"
        else "exiftool-vendored.pl/bin/exiftool"
    )
)
MARK = "GeoStamp Studio | SYNTHETIC GPS AND TIME | Not verified capture data"
FMT = "%Y:%m:%d %H:%M:%S"
EXT = {".jpeg", ".jpg", ".png", ".tiff", ".tif", ".webp", ".heic"}


def run(*args, description=None):
    if description is None:
        return _invoke(args)
    if not description:
        return _invoke(args, ["-XMP-dc:Description-x-default="])
    # Avoid Windows ANSI conversion and keep multiline captions out of the
    # argument stream. ExifTool reads the value itself from this UTF-8 file.
    with tempfile.TemporaryDirectory() as tmp:
        caption = Path(tmp) / "caption.txt"
        caption.write_bytes(description.encode("utf-8"))
        return _invoke(args, [f"-XMP-dc:Description-x-default<={caption}"])


def _invoke(args, extra=()):
    # Feed absolute paths through UTF-8 stdin to avoid the Windows command line limit.
    paths = [str(x.absolute()) for x in args if isinstance(x, Path)]
    opts = [str(x) for x in args if not isinstance(x, Path)]
    if any("\n" in x or "\r" in x for x in paths):
        raise ValueError("Недопустимый перевод строки в имени файла")
    content = None
    if paths or extra:
        opts.extend(["-@", "-"])
        content = ("\n".join([*extra, *paths]) + "\n").encode("utf-8")
    p = subprocess.run(
        [str(TOOL), "-config", "", "-charset", "filename=UTF8", *opts],
        input=content,
        check=False,
        capture_output=True,
        timeout=100,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if p.returncode:
        raise ValueError(p.stderr.decode("utf8", "replace") or "ExifTool error")
    return p.stdout


def read(path):
    d = json.loads(
        run(
            "-j",
            "-n",
            "-EXIF:all",
            "-XMP-dc:Description",
            "-ImageWidth",
            "-ImageHeight",
            path,
        )
    )[0]
    return normalize(d)


def normalize(d):
    for k, s in [("GPSLatitude", "S"), ("GPSLongitude", "W")]:
        if k in d:
            d[k] = abs(float(d[k])) * (-1 if d.get(k + "Ref") == s else 1)
    return d


def inspect_many(pairs):
    try:
        data = json.loads(
            run(
                "-j",
                "-n",
                "-EXIF:GPSLatitude",
                "-EXIF:GPSLongitude",
                "-EXIF:GPSLatitudeRef",
                "-EXIF:GPSLongitudeRef",
                "-EXIF:DateTimeOriginal",
                "-ImageWidth",
                "-ImageHeight",
                *[p for p, _ in pairs],
            )
        )
        indexed = {Path(d["SourceFile"]): normalize(d) for d in data}
    except (ValueError, KeyError, subprocess.TimeoutExpired):
        indexed = {}
    return [inspect(p, root, indexed.get(p.absolute())) for p, root in pairs]


def inspect(path, root=None, info=None):
    r = dict(
        path=str(path),
        root=str(root or path.parent),
        name=path.name,
        size=0,
        status="Готово",
        error="",
    )
    try:
        r["size"] = path.stat().st_size
        d = info or read(path)
        if not d.get("ImageWidth"):
            raise ValueError("Не удалось прочитать изображение")
        r.update(
            old=d.get("DateTimeOriginal"),
            lat=d.get("GPSLatitude"),
            lon=d.get("GPSLongitude"),
            resolution=f"{d['ImageWidth']} × {d['ImageHeight']}",
        )
    except Exception as exc:
        r.update(status="Ошибка", error=str(exc))
    return r


@lru_cache(400)
def thumb(path):
    with Image.open(path) as im:
        im.draft("RGB", (256, 180))
        im.thumbnail((256, 180))
        stream = BytesIO()
        ImageOps.exif_transpose(im).convert("RGB").save(stream, "JPEG")
        return "data:image/jpeg;base64," + base64.b64encode(stream.getvalue()).decode()


def description_for_copy(old: str, include_note: bool) -> str:
    """Only treat the exact GeoStamp prefix as an application note."""
    if old == MARK:
        return MARK if include_note else ""
    if old.startswith(MARK + " | "):
        return old if include_note else old.removeprefix(MARK + " | ")
    if include_note:
        return MARK + (" | " + old if old else "")
    return old


def write(r, folder, *, include_note=False):
    src = Path(r["path"])
    x, y = r["point"]
    dt = datetime.fromisoformat(r["stamp"])
    if not dt.tzinfo or not (-180 <= x <= 180 and -90 <= y <= 90):
        raise ValueError("Проверьте GPS и часовой пояс")
    utc = dt.astimezone(timezone.utc)
    folder.mkdir(exist_ok=True, parents=True)
    if shutil.disk_usage(folder).free < src.stat().st_size * 3 + 1000000:
        raise OSError("Недостаточно места")
    fd, tmp = tempfile.mkstemp(suffix=src.suffix, dir=folder)
    os.close(fd)
    path = Path(tmp)
    try:
        with Image.open(src) as im:
            im.verify()
        shutil.copyfile(src, path)
        tags = dict(
            DateTimeOriginal=dt.strftime(FMT),
            ModifyDate=dt.strftime(FMT),
            CreateDate=dt.strftime(FMT),
            GPSDateStamp=utc.strftime("%Y:%m:%d"),
            GPSTimeStamp=utc.strftime("%H:%M:%S"),
            GPSLatitudeRef="S" if y < 0 else "N",
            GPSLongitudeRef="W" if x < 0 else "E",
            OffsetTimeOriginal=dt.isoformat()[-6:],
        )
        old = str(read(path).get("Description", ""))
        label = description_for_copy(old, include_note)
        run(
            "-overwrite_original",
            "-n",
            *[f"-EXIF:{k}={v}" for k, v in tags.items()],
            f"-EXIF:GPSLatitude={abs(y)}",
            f"-EXIF:GPSLongitude={abs(x)}",
            "-EXIF:GPSVersionID=2 3 0 0",
            path,
            description=label if label != old else None,
        )
        d = read(path)
        for k, v in tags.items():
            if d.get(k) != v:
                raise ValueError(f"Ошибка проверки {k}: {d.get(k)} ≠ {v}")
        if (
            str(d.get("Description", "")) != label
            or d.get("GPSVersionID") != "2 3 0 0"
            or abs(d["GPSLatitude"] - y) > 1e-7
            or abs(d["GPSLongitude"] - x) > 1e-7
        ):
            raise ValueError("Не прошла проверка GPS/XMP")
        with Image.open(path) as im:
            im.verify()
        for i in range(10000):
            dest = folder / (src.stem + "_geo" + (f"_{i}" if i else "") + src.suffix)
            try:
                if os.name == "nt":
                    path.rename(dest)
                else:
                    os.link(path, dest)
                return str(dest)
            except FileExistsError:
                continue
        raise OSError("Слишком много совпадений имён")
    finally:
        path.unlink(missing_ok=True)
