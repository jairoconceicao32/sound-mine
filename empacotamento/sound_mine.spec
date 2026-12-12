import shutil
import struct
from pathlib import Path

from PyInstaller.utils.hooks import copy_metadata

if struct.calcsize("P") != 8:
    raise SystemExit("O Sound Mine só é gerado com o Python de 64 bits.")

ROOT = Path(SPECPATH).parent
NAME = "Sound Mine"
DOCS_SOURCE = ROOT / "documentação"
DOCS_TARGET = "docs"
EXCLUDED = {
    "libportaudio64bit-asio.dll",
    "nvdacontrollerclient32.dll",
    "pctkusr.dll",
    "zdsrapi.dll",
    "dolapi.dll",
    "saapi32.dll",
}

docs = sorted(DOCS_SOURCE.glob("*.txt"))
if not docs:
    raise SystemExit(f"Nenhum manual encontrado em {DOCS_SOURCE}.")

datas = [(str(path), "lang") for path in sorted((ROOT / "lang").glob("*.lang"))]
datas += [(str(path), "sounds/interface") for path in sorted((ROOT / "sounds" / "interface").glob("*.ogg"))]
datas += [(str(ROOT / "LICENSE"), ".")]
for package in ("wxPython", "av", "sounddevice", "soundfile"):
    datas += copy_metadata(package)

analysis = Analysis([str(ROOT / "sound_mine.py")], pathex=[str(ROOT)], datas=datas)
analysis.binaries = [item for item in analysis.binaries if Path(item[0]).name.lower() not in EXCLUDED]
analysis.datas = [item for item in analysis.datas if Path(item[0]).name.lower() not in EXCLUDED]

pyz = PYZ(analysis.pure)
exe = EXE(pyz, analysis.scripts, [], exclude_binaries=True, name=NAME, icon="NONE",
          console=False, debug=False, strip=False, upx=False)
COLLECT(exe, analysis.binaries, analysis.datas, strip=False, upx=False, name=NAME)

docs_folder = Path(DISTPATH) / NAME / DOCS_TARGET
if docs_folder.exists():
    shutil.rmtree(docs_folder)
docs_folder.mkdir()
for path in docs:
    shutil.copy2(path, docs_folder / path.name)
