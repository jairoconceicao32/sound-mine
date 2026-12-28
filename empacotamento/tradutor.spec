import struct
import sys
from pathlib import Path

from PyInstaller.utils.hooks import copy_metadata

if struct.calcsize("P") != 8:
    raise SystemExit("O editor de traduções só é gerado com o Python de 64 bits.")

ROOT = Path(SPECPATH).parent
EXCLUDED = {
    "libportaudio64bit-asio.dll",
    "nvdacontrollerclient32.dll",
    "pctkusr.dll",
    "zdsrapi.dll",
    "dolapi.dll",
    "saapi32.dll",
}

sys.path.insert(0, str(ROOT))
from src.translator.phrases import PHRASES_NAME, PhraseListError, collect_text

try:
    phrases = collect_text()
except PhraseListError as error:
    raise SystemExit(f"Lista de frases não gerada: {error}.")
phrases_path = Path(workpath) / PHRASES_NAME
phrases_path.write_text(phrases, encoding="utf-8", newline="\n")

datas = [(str(path), "lang") for path in sorted((ROOT / "lang").glob("*.lang"))]
datas += [(str(phrases_path), "lang")]
datas += [(str(path), "sounds/interface") for path in sorted((ROOT / "sounds" / "interface").glob("*.ogg"))]
datas += [(str(ROOT / "LICENSE"), ".")]
for package in ("wxPython", "sounddevice", "soundfile"):
    datas += copy_metadata(package)

analysis = Analysis([str(ROOT / "tradutor.py")], pathex=[str(ROOT)], datas=datas, excludes=["av"])
analysis.binaries = [item for item in analysis.binaries if Path(item[0]).name.lower() not in EXCLUDED]
analysis.datas = [item for item in analysis.datas if Path(item[0]).name.lower() not in EXCLUDED]

pyz = PYZ(analysis.pure)
EXE(pyz, analysis.scripts, analysis.binaries, analysis.datas, [], name="tradutor", icon="NONE",
    console=False, debug=False, strip=False, upx=False)
