"""Entry point of `uv run dev`: the backend and the dashboard together.

Starts both on the host and port of their configs, tells the dashboard the
backend's URL in BACKEND_URL, and stops both when either stops or on Ctrl-C.
"""

import os
import shutil
import signal
import subprocess
import sys
import time
from types import FrameType

from app.core.config import REPO_ROOT, load_config

DASHBOARD_DIR = REPO_ROOT / "dashboard"


def _interrupt(signum: int, frame: FrameType | None) -> None:
    raise KeyboardInterrupt


def main() -> None:
    config = load_config()
    server = config.server
    dashboard = config.dashboard_server
    npm = shutil.which("npm")
    if npm is None:
        sys.exit("npm is not installed. See README.md.")
    if not (DASHBOARD_DIR / "node_modules").is_dir():
        sys.exit("The dashboard is not installed. Run make install first.")

    backend_args = [sys.executable, "-m", "uvicorn", "app.main:create_app"]
    backend_args += ["--factory", "--host", server.host, "--port", str(server.port)]
    if server.reload:
        backend_args += ["--reload", "--reload-dir", str(REPO_ROOT / "app")]
    dashboard_args = [npm, "run", "dev", "--", "--hostname", dashboard.host]
    dashboard_args += ["--port", str(dashboard.port)]

    # Stop both on Ctrl-C or a kill, even when started with SIGINT ignored, as
    # a background job is.
    signal.signal(signal.SIGINT, signal.default_int_handler)
    signal.signal(signal.SIGTERM, _interrupt)
    processes = [
        subprocess.Popen(backend_args, cwd=REPO_ROOT),
        subprocess.Popen(
            dashboard_args,
            cwd=DASHBOARD_DIR,
            env={**os.environ, "BACKEND_URL": server.url},
        ),
    ]
    print(f"Backend at {server.url}, dashboard at {dashboard.url}", flush=True)
    try:
        while all(p.poll() is None for p in processes):
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        for process in processes:
            if process.poll() is None:
                process.terminate()
        for process in processes:
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
