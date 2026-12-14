import json
import logging
import os
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QIcon, QShortcut, QKeySequence
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from app.batch import Batch
from app.metadata import FILTER, ROOT, run, thumb
from app.studio import Studio


class Bridge(QObject):
    result = Signal(int, str)
    progress = Signal(str)
    dropped = Signal(str)

    def __init__(self, view, home):
        super().__init__(view)
        self.view = view
        self.pool = ThreadPoolExecutor(1)
        self.images = ThreadPoolExecutor(3)
        self.studio = Studio(home)
        self.studio.progress = lambda p: self.progress.emit(json.dumps(p))
        self.active = 0
        self.finished = 0

    @Slot(int, str, str)
    def call(self, i, op, raw):
        d = json.loads(raw)

        def send(value):
            self.result.emit(i, json.dumps(dict(value=value), ensure_ascii=False))

        if op == "mapScreen":
            if d["enabled"] and not self.view.isFullScreen():
                self.was_maximized = self.view.isMaximized()
                self.view.showFullScreen()
            elif not d["enabled"] and self.view.isFullScreen():
                if getattr(self, "was_maximized", False):
                    self.view.showMaximized()
                else:
                    self.view.showNormal()
            self.view.escapeShortcut.setEnabled(self.view.isFullScreen())
            return send(self.view.isFullScreen())
        if op == "control":
            job = self.studio.job
            {"pause": job.resume.clear, "resume": job.resume.set, "cancel": job.cancel}[
                d["action"]
            ]()
            return send(True)
        if op == "folder":
            return send(
                QFileDialog.getExistingDirectory(self.view, "Папка для копий и отчётов")
            )
        if op == "import" and not d.get("paths"):
            if d["kind"] == "files":
                d["paths"] = QFileDialog.getOpenFileNames(
                    self.view,
                    "Добавить фотографии",
                    "",
                    FILTER,
                )[0]
            else:
                d["paths"] = [
                    QFileDialog.getExistingDirectory(self.view, "Выберите папку")
                ]
            if not any(d["paths"]):
                return send(None)
        if op in ("readJson", "writeJson"):
            if op == "readJson":
                file = QFileDialog.getOpenFileName(
                    self.view, "Импорт", "", "JSON (*.json *.geojson)"
                )[0]
            else:
                file = QFileDialog.getSaveFileName(
                    self.view,
                    "Экспорт",
                    "zones.geojson" if d["kind"] == "zones" else "GeoStamp.json",
                    "JSON (*.json *.geojson)",
                )[0]
            if not file:
                return send(None)
            if not file.lower().endswith((".json", ".geojson")):
                file += ".json"
            d["file"] = file
        if op == "open":
            path = Path(d["c"]["output"]) if d["c"]["output"] else self.studio.home
            return send(
                path.is_dir()
                and QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
            )
        if op == "thumb":
            if not 0 <= d["id"] < len(self.studio.rows):
                return send("")
            path = self.studio.rows[d["id"]]["path"]
        if op in ("run", "photoExport", "import", "plan", "gps", "date"):
            self.studio.job = Batch()

        def work():
            try:
                send(thumb(path) if op == "thumb" else self.studio.run(op, d))
            except Exception as e:
                logging.exception("Ошибка %s", op)
                self.result.emit(i, json.dumps(dict(error=str(e) or type(e).__name__)))
            finally:
                if op != "thumb":
                    self.finished += 1

        if op != "thumb":
            self.active += 1
        (self.images if op == "thumb" else self.pool).submit(work)


class Page(QWebEnginePage):
    def acceptNavigationRequest(self, url, kind, main):
        if url == QUrl.fromLocalFile(str(ROOT / "web/index.html")):
            return True
        if url.scheme() == "https" and url.host() == "www.openstreetmap.org":
            QDesktopServices.openUrl(url)
        return False

    def javaScriptConsoleMessage(self, level, msg, line, src):
        logging.info("web %s %s %s", src, line, msg)


class View(QWebEngineView):
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        e.acceptProposedAction()

    def dropEvent(self, e):
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if paths:
            self.bridge.dropped.emit(json.dumps(paths))

    def closeEvent(self, e):
        if self.bridge.active != self.bridge.finished:
            e.ignore()
            QMessageBox.information(
                self,
                "GeoStamp",
                "Дождитесь завершения операции или нажмите «Отменить».",
            )
            return
        super().closeEvent(e)


def main(flow=None):
    smoke = "--smoke" in sys.argv
    home = (
        Path(tempfile.mkdtemp())
        if smoke
        else Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local/share"))
        / "GeoStampStudio"
    )
    home.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        filename=home / "studio.log",
        encoding="utf8",
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    if smoke:
        print(home, run("-ver"), flush=True)
    app = QApplication([])
    view = View()
    view.setPage(Page(view))
    view.bridge = Bridge(view, home)
    channel = QWebChannel(view.page())
    channel.registerObject("studio", view.bridge)
    view.page().setWebChannel(channel)
    settings = view.settings()
    settings.setAttribute(
        QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True
    )
    settings.setAttribute(
        QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True
    )
    # Qt owns the window state. Keep shortcuts working even when Leaflet has focus.
    for key in ("Esc", "F11"):
        shortcut = QShortcut(QKeySequence(key), view)
        if key == "Esc":
            view.escapeShortcut = shortcut
            shortcut.setEnabled(False)
        shortcut.setAutoRepeat(False)
        shortcut.activated.connect(
            lambda k=key: view.page().runJavaScript(f"window.mapKey?.('{k}')")
        )
    view.resize(1320, 840)
    view.setWindowTitle("GeoStamp Studio")
    view.setWindowIcon(QIcon(str(ROOT / "web/icon.svg")))
    view.load(QUrl.fromLocalFile(str(ROOT / "web/index.html")))
    view.show()
    if smoke:
        if flow:
            flow(view)

        def check(ok):
            if ok:
                if os.getenv("GEOSTAMP_SCREENSHOT"):
                    view.grab().save(os.environ["GEOSTAMP_SCREENSHOT"])
                app.exit(0)
            else:
                QTimer.singleShot(500, poll)

        def poll():
            view.page().runJavaScript(
                "document.body?.dataset.flow==='ok'"
                if flow
                else "document.body?.dataset.ready==='yes' && !!window.L?.Control.Draw",
                check,
            )

        QTimer.singleShot(1500, poll)
        QTimer.singleShot(30000, lambda: app.exit(1))
    code = app.exec()
    view.bridge.pool.shutdown()
    view.bridge.images.shutdown(cancel_futures=True)
    return code


if __name__ == "__main__":
    sys.exit(main())
