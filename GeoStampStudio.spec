from PyInstaller.utils.hooks import collect_data_files,copy_metadata
import sys
import os
from pathlib import Path
iswin=sys.platform=='win32'
pkg='node_modules/exiftool-vendored.'+('exe' if iswin else 'pl')
data=[('web','web'),('README.md','.'),('NOTICE.md','.'),(pkg,pkg)]
for name in ['leaflet','leaflet-draw']:
    root='node_modules/'+name
    data.extend([(root+'/dist',root+'/dist'),(root+'/package.json',root)])
data.append(('node_modules/leaflet/LICENSE','node_modules/leaflet'))
for name in ['tzdata','pyproj']:
    data+=collect_data_files(name)
for name in ['Pillow','pyproj','PySide6','shapely','openpyxl','tzdata','numpy','pillow-heif','et_xmlfile','PySide6-WebEngine']:
    data+=copy_metadata(name)
a=Analysis(['main.py'],datas=data,hiddenimports=['PySide6.QtWebEngineCore','PySide6.QtSvg'],excludes=['matplotlib','pandas','scipy','IPython','pytest','torch','tensorflow','notebook','numba','cv2','sklearn','tkinter'])
pyz=PYZ(a.pure)
exe=EXE(pyz,a.scripts,[],exclude_binaries=True,name='GeoStampStudio',console=False,upx=False,icon='web/icon.ico' if iswin else None)
coll=COLLECT(exe,a.binaries,a.datas,name='GeoStampStudio',upx=False)
