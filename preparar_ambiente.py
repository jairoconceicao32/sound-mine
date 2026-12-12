import argparse
from pathlib import Path
import struct
import subprocess
import sys
import venv


ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(
        description="Prepara o Sound Mine com o Python que executou este comando."
    )
    parser.add_argument("--venv", default=".venv", help="Pasta do ambiente (padrão: .venv).")
    args = parser.parse_args()

    if sys.platform != "win32" or struct.calcsize("P") != 8:
        print("O Sound Mine requer Windows e Python de 64 bits.", file=sys.stderr)
        return 1
    if sys.version_info < (3, 12):
        print("Use Python 3.12 ou mais recente.", file=sys.stderr)
        return 1

    folder = Path(args.venv)
    if not folder.is_absolute():
        folder = ROOT / folder
    folder = folder.resolve()
    python = folder / "Scripts" / "python.exe"

    try:
        if folder.exists():
            if not (folder / "pyvenv.cfg").is_file() or not python.is_file():
                print(f"A pasta {folder} não é um ambiente válido. Use --venv com outra pasta.", file=sys.stderr)
                return 1
            result = subprocess.run(
                [str(python), "-I", "-c", "import sys, struct; print(f'{sys.version_info.major}.{sys.version_info.minor}:{struct.calcsize(\"P\") * 8}')"],
                check=True, capture_output=True, text=True,
            )
            expected = f"{sys.version_info.major}.{sys.version_info.minor}:64"
            if result.stdout.strip() != expected:
                print(
                    f"O ambiente {folder} usa outro Python. "
                    "Use --venv com outra pasta para criar um ambiente separado.",
                    file=sys.stderr,
                )
                return 1
        else:
            print(f"Criando {folder} com Python {sys.version.split()[0]}...", flush=True)
            venv.EnvBuilder(with_pip=True).create(folder)

        subprocess.run(
            [str(python), "-m", "pip", "install", "--only-binary=:all:", "-r", str(ROOT / "requirements.txt")],
            check=True,
        )
        subprocess.run([str(python), "-m", "pip", "check"], check=True)
    except (OSError, subprocess.CalledProcessError) as error:
        print(f"Não foi possível preparar o ambiente: {error}", file=sys.stderr)
        return 1

    print(f'Ambiente pronto. Para abrir: & "{python}" "{ROOT / "sound_mine.py"}"')
    return 0


if __name__ == "__main__":
    sys.exit(main())
