import hashlib
import importlib.util
import sys
from pathlib import Path

SPEECH_DLLS = ("nvdaControllerClient64.dll", "PCTKUSR64.dll", "ZDSRAPI_x64.dll")
REQUIRED = (
    "Sound Mine.exe",
    *(f"_internal/accessible_output2/lib/{name}" for name in SPEECH_DLLS),
    "_internal/pywin32_system32/pythoncom314.dll",
    "_internal/pywin32_system32/pywintypes314.dll",
    "_internal/_soundfile_data/libsndfile_x64.dll",
    "_internal/_sounddevice_data/portaudio-binaries/libportaudio64bit.dll",
)
RUNTIME_DLLS = ("msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll")
METADATA = ("wxpython", "av", "sounddevice", "soundfile")
FORBIDDEN_FILES = {
    "libportaudio64bit-asio.dll",
    "nvdacontrollerclient32.dll",
    "pctkusr.dll",
    "zdsrapi.dll",
    "dolapi.dll",
    "saapi32.dll",
    "settings.dat",
    "settings.dat.invalido",
    "catalogo.txt",
}
FORBIDDEN_DIRS = ("logs", "tests", "venv")
DOCS_SOURCE = "documentação"
DOCS_TARGET = "docs"


class Report:
    def __init__(self) -> None:
        self.problems = 0

    def line(self, ok: bool, status: str, text: str) -> None:
        if not ok:
            self.problems += 1
        print(f"{'OK' if ok else status:10} {text}")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def compare(report: Report, source: Path, copy: Path, label: str) -> None:
    if not copy.is_file():
        report.line(False, "FALTA", label)
    else:
        report.line(sha256(copy) == sha256(source), "DIFERENTE", label)


def check_required(report: Report, dist: Path) -> None:
    for name in REQUIRED:
        report.line((dist / name).is_file(), "FALTA", name)


def check_runtime(report: Report, dist: Path) -> None:
    found = {path.name.lower(): path for path in dist.rglob("*.dll")}
    for name in RUNTIME_DLLS:
        path = found.get(name)
        report.line(path is not None, "FALTA", path.relative_to(dist).as_posix() if path else name)


def check_metadata(report: Report, internal: Path) -> None:
    folders = [path.name.lower() for path in internal.glob("*.dist-info")]
    for name in METADATA:
        report.line(any(folder.startswith(f"{name}-") for folder in folders), "FALTA", f"metadados de {name}")


def check_av_libs(report: Report, internal: Path) -> None:
    spec = importlib.util.find_spec("av")
    if spec is None or spec.origin is None:
        report.line(False, "FALTA", "av no ambiente de build")
        return
    source = Path(spec.origin).parent.parent / "av.libs"
    for path in sorted(source.glob("*.dll")):
        compare(report, path, internal / "av.libs" / path.name, f"_internal/av.libs/{path.name}")


def check_resources(report: Report, dist: Path, internal: Path, root: Path) -> None:
    pairs = [(path, internal / "lang" / path.name) for path in sorted((root / "lang").glob("*.lang"))]
    pairs += [(path, internal / "sounds" / "interface" / path.name)
              for path in sorted((root / "sounds" / "interface").glob("*.ogg"))]
    pairs.append((root / "LICENSE", internal / "LICENSE"))
    for source, copy in pairs:
        compare(report, source, copy, copy.relative_to(dist).as_posix())
    expected = {copy for _, copy in pairs}
    for folder in (internal / "lang", internal / "sounds" / "interface"):
        if folder.is_dir():
            for path in sorted(folder.iterdir()):
                if path not in expected:
                    report.line(False, "PROIBIDO", path.relative_to(dist).as_posix())


def check_docs(report: Report, dist: Path, root: Path) -> None:
    sources = sorted((root / DOCS_SOURCE).glob("*.txt"))
    target = dist / DOCS_TARGET
    if not sources:
        report.line(False, "FALTA", f"manuais em {DOCS_SOURCE}")
    for source in sources:
        compare(report, source, target / source.name, f"{DOCS_TARGET}/{source.name}")
    expected = {source.name for source in sources}
    if target.is_dir():
        for path in sorted(target.iterdir()):
            if path.name not in expected:
                report.line(False, "PROIBIDO", path.relative_to(dist).as_posix())


def check_forbidden(report: Report, dist: Path, internal: Path) -> None:
    found = [path for path in dist.rglob("*") if path.is_file() and path.name.lower() in FORBIDDEN_FILES]
    found += [folder / name for folder in (dist, internal) for name in FORBIDDEN_DIRS if (folder / name).exists()]
    for path in found:
        report.line(False, "PROIBIDO", path.relative_to(dist).as_posix())
    if not found:
        report.line(True, "", "nenhum arquivo ou pasta proibida")


def main() -> int:
    if len(sys.argv) != 3:
        print("uso: conferir_build.py <pasta do pacote> <pasta do repositório>")
        return 2
    dist = Path(sys.argv[1]).resolve()
    root = Path(sys.argv[2]).resolve()
    internal = dist / "_internal"
    report = Report()
    if not internal.is_dir():
        report.line(False, "FALTA", "_internal")
    else:
        check_required(report, dist)
        check_runtime(report, dist)
        check_metadata(report, internal)
        check_av_libs(report, internal)
        check_resources(report, dist, internal, root)
        check_docs(report, dist, root)
        check_forbidden(report, dist, internal)
    print(f"\nproblemas: {report.problems}")
    return 1 if report.problems else 0


if __name__ == "__main__":
    sys.exit(main())
