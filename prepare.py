from pathlib import Path
import zipfile
src=Path('.')
with zipfile.ZipFile('python313.zip','w',compression=zipfile.ZIP_STORED) as z:
 lib=src/'python/install/lib/python3.13'
 for file in lib.rglob('*.py'):
  rel=file.relative_to(lib)
  if not set(rel.parts)&{'test','tests','site-packages','idlelib','ensurepip','tkinter','turtledemo','venv','unittest','__phello__'}:z.write(file,rel.as_posix())

