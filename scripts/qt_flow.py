"""Run from the root with python -m scripts.qt_flow. Uses isolated synthetic data."""

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image
from PySide6.QtCore import QTimer

from app.metadata import read
from main import main

workspace = TemporaryDirectory()
folder = Path(workspace.name)
src = folder / "пример.jpg"
Image.new("RGB", (100, 80), "green").save(src)
initial = src.read_bytes()


def start(view):

    def check(ready):
        if not ready:
            QTimer.singleShot(200, poll)
            return
        code = r"""
  (async()=>{
    if ($("coach").hidden) throw Error("No tour")
    for(let i=1;i<lessons.length;i++) {
      $("nextTip").click()
      if(!targetTip?.getClientRects().length || tipIndex!==i) throw Error("Hint "+i)
    }
    $("noHints").click()
    $("nextTip").click()
    if((await api("init")).hints || !$("coach").hidden) throw Error("Hints setting")
    output=FOLDER
    $("filter").value = "missing"
    $("state").value = "Ошибка"
    await importPaths([FOLDER, SOURCE])
    if(visible().length !== 1 || !$("importInfo").textContent.includes("Добавлено 1")) throw Error("Hidden import")
    if(rows.length!==1)throw Error('Import')
    show(10)
    $("mirror").click()
    $("rotation").value=90
    $("edge").value=50
    $("strip").checked=true
    await drawProof()
    if(!$("proof").src.startsWith("data:image/"))throw Error("Preview")
    await commitPhoto(false)
    if(!rows[0].adjustments?.mirror)throw Error("Apply")
    show(2)
    map.fire('draw:created',{layerType:'rectangle',layer:L.rectangle([[55.7,37.5],[55.8,37.7]])})
    const pause = ms => new Promise(resolve=>setTimeout(resolve,ms))
    for (const exit of ["button", "Escape", "F11"]) {
      if (!(await mapScreen(true))) throw Error("Not fullscreen")
      await pause(150)
      if (!$("leaveMap").getClientRects().length || $("map").clientHeight < innerHeight*0.9)
        throw Error("Map size or exit button")
      if(exit==="button") $("leaveMap").click()
      else document.dispatchEvent(new KeyboardEvent("keydown",{key:exit}))
      await pause(150)
      if (!$("leaveMap").hidden || $("mapFrame").classList.contains("expanded") || zones.length!==1)
        throw Error("Exit "+exit)
    }
    show(3)
    await plan('plan')
    if(!rows[0].point||!rows[0].stamp||!document.querySelector('tbody tr'))throw Error('Plan')
    show(5)
    if(config().includeNote!==false)throw Error('Note should be off by default')
    $('includeNote').checked=true
    if(config().includeNote!==true)throw Error('Note control')
    restore({...config(),includeNote:undefined})
    if(config().includeNote!==false)throw Error('Old project default')
    let r=await task('run',{retry:false})
    if(r.info.ok!==1||!r.report)throw Error(JSON.stringify(r))
    await local('project','save','Smoke')
    await local('template','save','Smoke')
    if((await local('history','list')).length!==1)throw Error('History')
    show(10)
    await new Promise(resolve => setTimeout(resolve, 600))
    if(document.querySelector('nav .active').dataset.step!=='10') throw Error('Nav')
    document.body.dataset.flow='ok'
  })().catch(e=>{console.error(String(e),e.stack);document.body.dataset.flow=String(e)})
  """.replace("FOLDER", json.dumps(str(folder))).replace("SOURCE", json.dumps(str(src)))
        view.page().runJavaScript(code)

    def poll():
        view.page().runJavaScript("document.body?.dataset.ready==='yes'", check)

    QTimer.singleShot(300, poll)


sys.argv.append("--smoke")
result = main(start)
assert (
    result == 0
    and src.read_bytes() == initial
    and (folder / "пример_geo.jpg").is_file()
    and list(folder.glob("*.xlsx"))
)
with Image.open(folder / "пример_geo.jpg") as saved:
    assert saved.size == (40, 50)
print("Qt workflow OK")
assert "Description" not in read(folder / "пример_geo.jpg")
workspace.cleanup()
