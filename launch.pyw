"""Run the firewall-authorized Python executable without a console window."""

import subprocess
import sys
import os
from pathlib import Path


if __name__ == "__main__":
    project = Path(__file__).resolve().parent
    python = Path(sys.executable).with_name("python.exe")
    environment = dict(os.environ, SOUNDDECK_LAUNCHER_PID=str(os.getpid()))
    result = subprocess.run([str(python), "-B", str(project / "server.py")],
                            cwd=project, env=environment,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    raise SystemExit(result.returncode)
