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

from PIL import Image, ImageOps, ImageEnhance, UnidentifiedImageError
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
# Only raster decoders that do not require external rendering programs.
RASTER = set("""
    JPEG PNG TIFF WEBP HEIF AVIF GIF BMP DIB JPEG2000 ICO ICNS PSD TGA PCX DCX
    PPM QOI DDS SGI SUN XBM XPM CUR MPO PCD BLP FITS IM MSP GBR
""".split())
RAW = {".cr2", ".cr3", ".nef", ".nrw", ".arw", ".dng", ".raf", ".rw2",
       ".orf", ".pef", ".srw", ".3fr", ".rwl", ".raw"}
EXT = {ext for ext, fmt in Image.registered_extensions().items() if fmt in RASTER}
EXT.update(RAW | {".jfi", ".jif", ".pjpeg", ".pjp", ".jfif", ".apng", ".avif", ".heif"})
FILTER = "Изображения (" + " ".join("*" + e for e in sorted(EXT)) + ");;Все файлы (*)"
NATIVE = {"JPEG": ".jpg", "PNG": ".png", "TIFF": ".tif", "WEBP": ".webp",
          "HEIF": ".heic", "AVIF": ".avif"}


def open_image(path):
    path = Path(path)
    if path.suffix.lower() in RAW:
        for tag in ("-JpgFromRaw", "-PreviewImage", "-OtherImage"):
            data = run("-b", tag, path)
            if data.startswith(b"\xff\xd8"):
                return Image.open(BytesIO(data), formats=["JPEG"])
        raise ValueError("В RAW нет доступного JPEG-превью")
    return Image.open(path, formats=tuple(f for f in Image.OPEN if f in RASTER))


def output_suffix(path, fmt):
    if path.suffix.lower() in RAW or fmt not in NATIVE:
        return ".jpg"
    ext = path.suffix.lower()
    if ext in {".jpg", ".jpeg", ".tif", ".tiff", ".png", ".webp", ".heic", ".heif", ".avif"}:
        if Image.registered_extensions().get(ext) == fmt:
            return path.suffix
    return NATIVE[fmt]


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


def _invoke(args, extra=(), *, partial=False):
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
    if p.returncode and not (partial and p.stdout):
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
    indexed = {}
    try:
        # Keep valid EXIF results even when a sibling is corrupt or unsupported.
        data = json.loads(_invoke([
            "-j", "-n", "-EXIF:GPSLatitude", "-EXIF:GPSLongitude",
            "-EXIF:GPSLatitudeRef", "-EXIF:GPSLongitudeRef", "-EXIF:DateTimeOriginal",
            *[p for p, _ in pairs],
        ], partial=True))
        for d in data:
            try:
                indexed[Path(d["SourceFile"])] = normalize(d)
            except (TypeError, ValueError, KeyError):
                continue
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass
    return [inspect(p, root, indexed.get(p.absolute(), {})) for p, root in pairs]


def inspect(path, root=None, info=None):
    r = dict(path=str(path), root=str(root or path.parent), name=path.name,
             size=0, status="Готово", error="")
    try:
        r["size"] = path.stat().st_size
        with open_image(path) as im:
            w, h = im.size
            fmt = im.format
            raw = path.suffix.lower() in RAW
            convert = raw or fmt not in NATIVE
            r["conversion"] = ("RAW → JPEG-превью" if raw else
                               f"{fmt} → JPEG" if convert else fmt)
            if getattr(im, "n_frames", 1) > 1:
                r["conversion"] += " · первый кадр" if convert else " · серия"
            if convert:
                im.load()
            else:
                im.verify()
        if info is None:
            try:
                info = read(path)
            except (OSError, ValueError, subprocess.TimeoutExpired):
                info = {}
        d = info
        r.update(
            old=d.get("DateTimeOriginal"),
            lat=d.get("GPSLatitude"),
            lon=d.get("GPSLongitude"),
            resolution=f"{w} × {h}",
        )
    except UnidentifiedImageError:
        r.update(status="Ошибка", error="Повреждённый файл или неподдерживаемый формат")
    except Exception as exc:
        r.update(status="Ошибка", error=str(exc) or type(exc).__name__)
    return r


def thumb(path):
    stat = Path(path).stat()
    return _thumbnail(path, stat.st_mtime_ns, stat.st_size)


@lru_cache(400)
def _thumbnail(path, mtime_ns, size):
    with open_image(path) as im:
        im.draft("RGB", (256, 180))
        im.thumbnail((256, 180))
        stream = BytesIO()
        ImageOps.exif_transpose(im).convert("RGB").save(stream, "JPEG")
        return "data:image/jpeg;base64," + base64.b64encode(stream.getvalue()).decode()


thumb.cache_clear = _thumbnail.cache_clear


def description_for_copy(old: str, include_note: bool) -> str:
    """Only treat the exact GeoStamp prefix as an application note."""
    if old == MARK:
        return MARK if include_note else ""
    if old.startswith(MARK + " | "):
        return old if include_note else old.removeprefix(MARK + " | ")
    if include_note:
        return MARK + (" | " + old if old else "")
    return old


LIMITS = {
    "rotation": (-180, 180, 0), "left": (0, 49, 0), "right": (0, 49, 0),
    "top": (0, 49, 0), "bottom": (0, 49, 0), "brightness": (0, 200, 100),
    "contrast": (0, 200, 100), "saturation": (0, 200, 100),
    "warmth": (-50, 50, 0), "edge": (0, 16000, 0), "quality": (1, 100, 92),
}


def recipe(values):
    result = {}
    for key, (low, high, default) in LIMITS.items():
        value = values.get(key, default)
        if type(value) is not int or not low <= value <= high:
            raise ValueError(f"Недопустимое значение {key} ({low}…{high})")
        result[key] = value
    for key in ("mirror", "strip"):
        result[key] = bool(values.get(key))
    return result


def render(src, settings, preview=False):
    a = recipe(settings)
    with open_image(src) as raw:
        if preview:
            raw.draft("RGB", (1400, 1400))
        im = ImageOps.exif_transpose(raw)
        if preview:
            im.thumbnail((1400, 1400))
        if im.has_transparency_data:
            rgba = im.convert("RGBA")
            im = Image.new("RGB", rgba.size, "white")
            im.paste(rgba, mask=rgba.getchannel("A"))
        else:
            im = im.convert("RGB")
    if a["mirror"]:
        im = ImageOps.mirror(im)
    if a["rotation"]:
        im = im.rotate(-a["rotation"], Image.Resampling.BICUBIC, expand=True, fillcolor="white")
    w, h = im.size
    im = im.crop((w*a["left"]//100, h*a["top"]//100,
                  w-w*a["right"]//100, h-h*a["bottom"]//100))
    edge = a["edge"]
    if edge and (not preview or edge < max(im.size)):
        size = tuple(max(1, round(d * edge / max(im.size))) for d in im.size)
        if size[0] * size[1] > 64000000 and not preview:
            raise ValueError("Уменьшите размер до 64 Мп или меньше")
        im = im.resize(size, Image.Resampling.LANCZOS)
    for name, effect in (("brightness", ImageEnhance.Brightness),
                         ("contrast", ImageEnhance.Contrast), ("saturation", ImageEnhance.Color)):
        if a[name] != 100:
            im = effect(im).enhance(a[name] / 100)
    if a["warmth"]:
        im = im.point([max(0, min(255, v + shift)) for shift in
                       (a["warmth"], 0, -a["warmth"]) for v in range(256)])
    return im


def preview(src, values):
    im = render(src, values, True)
    im.thumbnail((900, 650))
    stream = BytesIO()
    im.save(stream, "JPEG", quality=recipe(values)["quality"])
    return "data:image/jpeg;base64," + base64.b64encode(stream.getvalue()).decode()


def save_pixels(src, path, values):
    a = recipe(values)
    im = render(src, a)
    im.save(path, "JPEG", quality=a["quality"])
    # The source filename follows -TagsFromFile in the UTF-8 argument stream.
    if "\n" in str(src) or "\r" in str(src):
        raise ValueError("Недопустимое имя файла")
    tags = ["-XMP:all", "-IPTC:all", "--XMP:Orientation"]
    if not a["strip"]:
        tags += ["-EXIF:all", "--IFD1:all", "--Orientation", "--ThumbnailImage",
                 f"-EXIF:ExifImageWidth={im.width}", f"-EXIF:ExifImageHeight={im.height}"]
    _invoke(["-overwrite_original", path], ["-TagsFromFile", str(src.absolute()), *tags])
    if a["strip"] and json.loads(run("-j", "-EXIF:all", path))[0].keys() - {"SourceFile"}:
        raise ValueError("Не удалось удалить EXIF")


def stamp_copy(r, path, include_note):
    x, y = r["point"]
    dt = datetime.fromisoformat(r["stamp"])
    if not dt.tzinfo or not (-180 <= x <= 180 and -90 <= y <= 90):
        raise ValueError("Проверьте GPS и часовой пояс")
    utc = dt.astimezone(timezone.utc)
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



def write(r, folder, *, include_note=False, photo_only=False):
    src = Path(r["path"])
    edits = r.get("adjustments")
    with open_image(src) as im:
        convert = im.format not in NATIVE or src.suffix.lower() in RAW
        suffix = ".jpg" if edits else output_suffix(src, im.format)
        im.verify()
    label = "_edit" if photo_only else "_geo"
    folder.mkdir(exist_ok=True, parents=True)
    if shutil.disk_usage(folder).free < src.stat().st_size * 3 + 1000000:
        raise OSError("Недостаточно места")
    fd, tmp = tempfile.mkstemp(suffix=suffix, dir=folder)
    os.close(fd)
    path = Path(tmp)
    try:
        if edits or convert:
            save_pixels(src, path, edits or {"quality": 95})
        else:
            shutil.copyfile(src, path)
        if not photo_only:
            stamp_copy(r, path, include_note)
        with Image.open(path) as im:
            im.verify()
        for i in range(10000):
            dest = folder / (src.stem + label + (f"_{i}" if i else "") + suffix)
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
