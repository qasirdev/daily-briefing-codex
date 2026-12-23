"""The macOS jobs (spec 017). No real job is touched: `launchctl` is a recorder here."""

import plistlib
from datetime import time
from pathlib import Path

import pytest

from backend.app.features.schedule.launchd import RUN, SERVE, JobRefused, Launchd

REPO, UV = Path("/work/repo"), Path("/opt/bin/uv")


class Recorder:
    """`stuck` stays loaded whatever is asked. Other jobs take one more look to go away."""

    def __init__(self, refuse: str = "", stuck: str = "") -> None:
        self.calls: list[list[str]] = []
        self.refuse, self.stuck = refuse, stuck
        self.stopping: set[str] = set()

    def __call__(self, args: list[str]) -> int:
        action, last = args[0], args[-1]
        if action == "print":
            loaded = last in self.stopping or bool(self.stuck and self.stuck in last)
            self.stopping.discard(last)
            return 0 if loaded else 113
        self.calls.append(args)
        if action == "bootout":
            self.stopping.add(last)
        return int(action == "bootstrap" and bool(self.refuse) and self.refuse in last)


def _launchd(home: Path, launchctl: Recorder) -> Launchd:
    return Launchd(home=home, uid=501, launchctl=launchctl, sleep=lambda _: None)


def _read(home: Path, label: str) -> dict[str, object]:
    path = home / "Library" / "LaunchAgents" / f"{label}.plist"
    return dict(plistlib.loads(path.read_bytes()))


def test_install_writes_both_jobs(tmp_path: Path) -> None:
    ctl = Recorder()
    for _ in range(2):
        _launchd(tmp_path, ctl).install(REPO, UV, time(8, 30))
    assert len(list((tmp_path / "Library" / "LaunchAgents").iterdir())) == 2
    run, serve = _read(tmp_path, RUN), _read(tmp_path, SERVE)
    command = [str(UV), "run", "--directory", str(REPO), "python", "-m", "backend.app.cli"]
    assert run["ProgramArguments"] == [*command, "run"]
    assert run["StartCalendarInterval"] == [
        {"Weekday": day, "Hour": 8, "Minute": 30} for day in range(1, 6)
    ]
    assert "RunAtLoad" not in run and "KeepAlive" not in run
    assert serve["ProgramArguments"] == [*command, "serve", "--port", "8010"]
    assert serve["RunAtLoad"] is True and serve["KeepAlive"] is True
    once = [
        step
        for label in (RUN, SERVE)
        for step in (
            ["bootout", f"gui/501/{label}"],
            ["bootstrap", "gui/501", str(tmp_path / f"Library/LaunchAgents/{label}.plist")],
        )
    ]
    assert ctl.calls == once * 2
    logs = Path(str(run["StandardErrorPath"])).parent
    assert logs.is_relative_to(tmp_path) and logs.stat().st_mode & 0o777 == 0o700


def test_remove_is_safe_to_repeat(tmp_path: Path) -> None:
    ctl = Recorder()
    _launchd(tmp_path, ctl).install(REPO, UV, time(9))
    for _ in range(2):
        _launchd(tmp_path, ctl).remove()
    assert list((tmp_path / "Library" / "LaunchAgents").iterdir()) == []
    assert ctl.calls[-1] == ["bootout", f"gui/501/{SERVE}"]


def test_a_job_that_will_not_stop_is_not_called_removed(tmp_path: Path) -> None:
    ctl = Recorder(stuck=RUN)
    _launchd(tmp_path, Recorder()).install(REPO, UV, time(9))
    with pytest.raises(JobRefused, match=RUN):
        _launchd(tmp_path, ctl).remove()
    # The other job is stopped all the same, and neither comes back at the next sign-in.
    assert [call[-1] for call in ctl.calls] == [f"gui/501/{RUN}", f"gui/501/{SERVE}"]
    assert list((tmp_path / "Library" / "LaunchAgents").iterdir()) == []


def test_a_refused_job_is_named(tmp_path: Path) -> None:
    with pytest.raises(JobRefused, match=SERVE):
        _launchd(tmp_path, Recorder(refuse=SERVE)).install(REPO, UV, time(9))
