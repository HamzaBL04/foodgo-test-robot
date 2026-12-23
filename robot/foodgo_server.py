"""Run FoodGO locally on its own test database. FoodGO itself is never edited.

Order on every run: stop -> seed -> start -> wait until it answers.
(Seeding deletes the database file, so the server must be stopped first, or Windows refuses.)
"""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from pathlib import Path

from .settings import Settings

_SECRET_WORDS = ("KEY", "TOKEN", "SECRET", "PASSWORD")


class FoodGoError(RuntimeError):
    pass


def _server_env(settings: Settings) -> dict[str, str]:
    """Environment for the FoodGO process: ours, minus anything secret, plus the test settings."""
    env = {k: v for k, v in os.environ.items() if not any(w in k.upper() for w in _SECRET_WORDS)}
    env.update(
        PORT=str(settings.port),
        FOODGO_DB=str(settings.db_path),  # absolute path inside the robot repo
        FOODGO_DEMO_MODE="true",  # the SMS code is shown on screen
        NODE_ENV="development",
        TZ="Africa/Tunis",
        ANTHROPIC_API_KEY="",
        FOODGO_OSRM_URL="",  # no outside routing service
    )
    return env


def foodgo_is_untouched(settings: Settings) -> list[str]:
    """Lines of `git status --porcelain` in the FoodGO folder. Empty list = nothing was changed."""
    out = subprocess.run(
        ["git", "-C", str(settings.foodgo_dir), "status", "--porcelain"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return [line for line in out.splitlines() if line.strip()]


def _port_open(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


class FoodGoServer:
    def __init__(self, settings: Settings, log_path: Path | None = None):
        self.settings = settings
        self.log_path = log_path
        self._proc: subprocess.Popen | None = None
        self._log = None

    # --- seed ---------------------------------------------------------------
    def seed(self) -> None:
        """`npm run seed` against the test database. Server must be stopped."""
        if self._proc is not None:
            raise FoodGoError("stop FoodGO before seeding (the seed deletes the database file)")
        npm = shutil.which("npm")
        if not npm:
            raise FoodGoError("npm not found on PATH")
        self.settings.db_path.parent.mkdir(parents=True, exist_ok=True)
        done = subprocess.run(
            [npm, "run", "seed", "--silent"],
            cwd=self.settings.foodgo_dir,
            env=_server_env(self.settings),
            capture_output=True,
            text=True,
            timeout=120,
        )
        if done.returncode != 0:
            raise FoodGoError(f"npm run seed failed:\n{done.stdout}\n{done.stderr}")

    # --- start / stop -------------------------------------------------------
    def start(self, wait_s: float = 30) -> None:
        if _port_open(self.settings.port):
            raise FoodGoError(
                f"port {self.settings.port} is already in use. Close whatever uses it; "
                "the robot never kills processes it did not start."
            )
        node = shutil.which("node")
        if not node:
            raise FoodGoError("node not found on PATH")
        stdout = subprocess.DEVNULL
        if self.log_path:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            self._log = open(self.log_path, "wb")
            stdout = self._log
        # `node` directly, not `npm start`: killing npm would leave node holding the port.
        self._proc = subprocess.Popen(
            [node, "src/server.js"],
            cwd=self.settings.foodgo_dir,
            env=_server_env(self.settings),
            stdout=stdout,
            stderr=subprocess.STDOUT,
        )
        deadline = time.monotonic() + wait_s
        while time.monotonic() < deadline:
            if self._proc.poll() is not None:
                raise FoodGoError(f"FoodGO exited at start-up (code {self._proc.returncode}); see {self.log_path}")
            try:
                with urllib.request.urlopen(self.settings.base_url + "/", timeout=2) as r:
                    if r.status == 200:
                        return
            except (urllib.error.URLError, OSError):
                time.sleep(0.3)
        self.stop()
        raise FoodGoError(f"FoodGO did not answer on {self.settings.base_url} within {wait_s}s")

    def stop(self) -> None:
        proc, self._proc = self._proc, None
        if proc is not None and proc.poll() is None:
            # /T kills the whole tree, /F forces it. Only the process we started.
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                raise FoodGoError(f"could not stop FoodGO (pid {proc.pid})") from None
        if self._log:
            self._log.close()
            self._log = None

    # --- the one thing callers use -----------------------------------------
    @contextmanager
    def fresh(self):
        """A freshly seeded FoodGO, stopped again on the way out."""
        self.stop()
        self.seed()
        self.start()
        try:
            yield self
        finally:
            self.stop()
