"""One-command setup on Windows: python install.py

Makes a private Python environment in .venv, installs the requirements, and adds the
"eclipse-ui" server to zWork (~/.zwork/mcp.json). Other servers in that file are kept.
"""
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def register(config_path: Path, python: Path):
    config = {}
    if config_path.exists() and config_path.read_text(encoding="utf-8-sig").strip():
        try:
            config = json.loads(config_path.read_text(encoding="utf-8-sig"))
        except ValueError as e:
            sys.exit(f"{config_path} is not valid JSON ({e}). It was left unchanged; fix it and run this again.")
    config.setdefault("mcpServers", {})["eclipse-ui"] = {
        "command": str(python), "args": [str(HERE / "run_server.py")]}
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(json.dumps(config, indent=2), encoding="utf-8")


def main():
    if sys.platform != "win32":
        sys.exit("This only works on Windows.")
    if sys.version_info < (3, 10):
        sys.exit("Python 3.10 or newer is needed.")
    venv = HERE / ".venv"
    python = venv / "Scripts" / "python.exe"
    if not python.exists():
        subprocess.check_call([sys.executable, "-m", "venv", str(venv)])
    subprocess.check_call([str(python), "-m", "pip", "install", "-r", str(HERE / "requirements.txt")])
    # load the server once so a broken install shows up here and not inside zWork
    subprocess.check_call([str(python), "-c", "import eclipse_ui.server"], cwd=HERE)
    config_path = Path.home() / ".zwork" / "mcp.json"
    register(config_path, python)
    print(f"\nDone. Added 'eclipse-ui' to {config_path}. Restart zWork, then see SETUP.md.")


if __name__ == "__main__":
    main()
