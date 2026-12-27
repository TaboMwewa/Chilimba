"""One command for a first look: installs the one package this needs, then opens the page.

  python start.py          (python3 start.py on Mac and Linux)

It installs into a .venv folder next to this file, so nothing else on your computer changes.
"""
import os
import subprocess
import sys
import venv
from pathlib import Path

HERE = Path(__file__).resolve().parent
PYTHON = HERE / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def ready(python):
    return subprocess.run([python, "-c", "import cryptography"], capture_output=True).returncode == 0


def main():
    if sys.version_info < (3, 10):
        raise SystemExit("Chilimba needs Python 3.10 or newer. Get it from python.org/downloads")
    python = sys.executable
    if not ready(python):
        python = str(PYTHON)
        if not PYTHON.exists() or not ready(python):
            print("First time only: installing one package. This takes about a minute...")
            try:
                venv.create(HERE / ".venv", with_pip=True)
                subprocess.run([python, "-m", "pip", "install", "-q", "--disable-pip-version-check",
                                "-r", str(HERE / "requirements.txt")], check=True)
            except (subprocess.CalledProcessError, OSError):
                raise SystemExit("That didn't work. Check your internet connection, then try this instead:\n"
                                 "  pip install -r requirements.txt\n  python run.py web") from None
    try:
        subprocess.run([python, str(HERE / "run.py"), "web", "--open", *sys.argv[1:]])
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
