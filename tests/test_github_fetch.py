import subprocess

import pytest

from backend.flow import github


def _fake_download(fail_times):
    calls = []

    def run(cmd, **k):
        calls.append(cmd)
        if len(calls) <= fail_times:
            raise subprocess.CalledProcessError(1, cmd)
        tmp = cmd[cmd.index("-D") + 1]
        (__import__("pathlib").Path(tmp) / "x").mkdir(parents=True)
        return subprocess.CompletedProcess(cmd, 0)
    return run, calls


def test_fetch_retries_a_timed_out_download(tmp_path, monkeypatch):
    run, calls = _fake_download(2)
    monkeypatch.setattr(github.subprocess, "run", run)
    monkeypatch.setattr(github, "FETCH_BACKOFF_S", 0)
    monkeypatch.setattr(github, "require_free", lambda *a, **k: None)
    dest = github.fetch(tmp_path, 7)
    assert len(calls) == 3 and (dest / "x").is_dir() and not (tmp_path / "runs/github/.7.partial").exists()


def test_fetch_gives_up_after_the_last_try(tmp_path, monkeypatch):
    run, calls = _fake_download(99)
    monkeypatch.setattr(github.subprocess, "run", run)
    monkeypatch.setattr(github, "FETCH_BACKOFF_S", 0)
    monkeypatch.setattr(github, "require_free", lambda *a, **k: None)
    with pytest.raises(subprocess.CalledProcessError):
        github.fetch(tmp_path, 7)
    assert len(calls) == github.FETCH_TRIES and not (tmp_path / "runs/github/7").exists()
