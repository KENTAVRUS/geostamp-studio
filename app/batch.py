import logging
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from datetime import datetime
from pathlib import Path
from threading import Event

from .metadata import write


class Batch:
    def __init__(self):
        self.resume = Event()
        self.resume.set()
        self.stop = Event()

    def cancel(self):
        self.stop.set()
        self.resume.set()

    def run(self, rows, c, update=lambda info: None, *, photo_only=False):
        if not rows or not photo_only and any(not r.get("point") or not r.get("stamp") for r in rows):
            raise ValueError("Сначала сформируйте полный план")
        if c["save"] != "near" and not c["output"]:
            raise ValueError("Выберите папку для копий")
        info = dict(total=len(rows), done=0, ok=0, errors=0)
        start = time.monotonic()

        def task(r):
            self.resume.wait()
            if self.stop.is_set():
                return
            src = Path(r["path"])
            folder = src.parent if c["save"] == "near" else Path(c["output"])
            r.pop("out", None)
            try:
                if c["save"] == "tree":
                    folder /= src.parent.relative_to(r["root"])
                dest = write(r, folder, include_note=c.get("includeNote", False), photo_only=photo_only)
                r.update(out=dest, status="Проверено", error="")
            except Exception as e:
                logging.exception("Ошибка записи %s", src)
                r.update(status="Ошибка", error=str(e))
            r["processed"] = datetime.now().astimezone().isoformat(timespec="seconds")
            return r["status"]

        workers = min(16, max(1, int(c["workers"])))
        if any(r.get("adjustments") or "→" in r.get("conversion", "") for r in rows):
            workers = min(workers, 2)
        with ThreadPoolExecutor(max_workers=workers) as pool:
            todo = iter(rows)
            pending = {}
            while True:
                while len(pending) < workers and not self.stop.is_set():
                    r = next(todo, None)
                    if not r:
                        break
                    pending[pool.submit(task, r)] = r["name"]
                    info["file"] = r["name"]
                    update(info.copy())
                if not pending:
                    break
                for f in wait(pending, return_when=FIRST_COMPLETED)[0]:
                    pending.pop(f)
                    status = f.result()
                    if status:
                        info["done"] += 1
                        info["ok" if status == "Проверено" else "errors"] += 1
                        info["eta"] = round(
                            (time.monotonic() - start) * (len(rows) / info["done"] - 1)
                        )
                        update(info.copy())
        info.update(
            seconds=round(time.monotonic() - start, 2), cancelled=self.stop.is_set()
        )
        return info
