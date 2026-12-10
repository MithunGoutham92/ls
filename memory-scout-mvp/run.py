"""Start the standalone local UI without depending on the caller's directory."""
import subprocess
import sys
from pathlib import Path

if __name__ == "__main__":
    folder = Path(__file__).resolve().parent
    raise SystemExit(subprocess.call([
        sys.executable, "-m", "streamlit", "run", str(folder / "app.py"),
        "--server.address=127.0.0.1", "--server.port=8502",
        "--browser.gatherUsageStats=false", "--server.headless=true",
    ], cwd=folder))
