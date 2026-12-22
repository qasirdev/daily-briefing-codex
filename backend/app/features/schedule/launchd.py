"""Installs the weekday run and the dashboard as launchd agents on macOS (spec 017)."""

import os
import plistlib
import subprocess
import time as clock
from collections.abc import Callable
from datetime import time
from pathlib import Path
from typing import Any

RUN, SERVE = "dev.daily-briefing-codex.run", "dev.daily-briefing-codex.serve"
PORT = 8010
MONDAY_TO_FRIDAY = range(1, 6)
LOOKS, LOOK_EVERY_S = 40, 0.25  # macOS stops a job in its own time


class JobRefused(Exception):
    """macOS did not start or stop a job. The message is its label."""


def launchctl(args: list[str]) -> int:
    command = ["/bin/launchctl", *args]
    return subprocess.run(command, capture_output=True, timeout=30, check=False).returncode  # noqa: S603


def system_zone() -> str:
    """The Mac's time zone by name, such as Europe/London."""
    return os.path.realpath("/etc/localtime").partition("zoneinfo/")[2]


class Launchd:
    def __init__(
        self,
        home: Path | None = None,
        uid: int | None = None,
        launchctl: Callable[[list[str]], int] = launchctl,
        sleep: Callable[[float], None] = clock.sleep,
    ) -> None:
        library = (home or Path.home()) / "Library"
        self._agents = library / "LaunchAgents"
        self._logs = library / "Logs" / "daily-briefing-codex"
        self._domain = f"gui/{os.getuid() if uid is None else uid}"
        self._launchctl, self._sleep = launchctl, sleep

    def _file(self, label: str) -> Path:
        return self._agents / f"{label}.plist"

    def _stop(self, label: str) -> bool:
        """Whether the job is gone. `bootout` also fails for a job that was not there."""
        job = f"{self._domain}/{label}"
        self._launchctl(["bootout", job])
        for _ in range(LOOKS):
            if self._launchctl(["print", job]) != 0:
                return True
            self._sleep(LOOK_EVERY_S)
        return False

    def install(self, repo: Path, uv: Path, at: time) -> None:
        self._agents.mkdir(parents=True, exist_ok=True)
        self._logs.mkdir(parents=True, exist_ok=True)
        self._logs.chmod(0o700)
        cli = [str(uv), "run", "--directory", str(repo), "python", "-m", "backend.app.cli"]
        mornings = [
            {"Weekday": day, "Hour": at.hour, "Minute": at.minute} for day in MONDAY_TO_FRIDAY
        ]
        jobs: dict[str, dict[str, Any]] = {
            RUN: {"ProgramArguments": [*cli, "run"], "StartCalendarInterval": mornings},
            SERVE: {
                "ProgramArguments": [*cli, "serve", "--port", str(PORT)],
                "RunAtLoad": True,
                "KeepAlive": True,
            },
        }
        for label, job in jobs.items():
            log = str(self._logs / f"{label.rpartition('.')[2]}.log")
            common = {
                "Label": label,
                "WorkingDirectory": str(repo),
                "StandardOutPath": log,
                "StandardErrorPath": log,
            }
            self._file(label).write_bytes(plistlib.dumps({**common, **job}))
            start = ["bootstrap", self._domain, str(self._file(label))]
            if not self._stop(label) or self._launchctl(start) != 0:
                raise JobRefused(label)

    def remove(self) -> None:
        for label in (RUN, SERVE):  # no file, no job after the next sign-in
            self._file(label).unlink(missing_ok=True)
        running = [label for label in (RUN, SERVE) if not self._stop(label)]
        if running:
            raise JobRefused(", ".join(running))
