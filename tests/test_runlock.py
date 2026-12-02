"""One morning run at a time: the lock the scheduled run, Run now and the dashboard's "running" line share."""
import subprocess
import sys

from autoapply import runlock


def test_second_holder_is_refused_and_released_on_exit(tmp_path):
    lock = tmp_path / "daily" / ".lock"
    with runlock.hold(lock) as got:
        assert got and runlock.held(lock)
        with runlock.hold(lock) as second:
            assert not second
    assert not runlock.held(lock)
    with runlock.hold(lock) as again:
        assert again


def test_held_without_a_lock_file(tmp_path):
    assert not runlock.held(tmp_path / "none")


def test_another_process_sees_it_held(tmp_path):
    # daily.sh's flock and the dashboard's check run in other processes: the lock must be seen across them.
    lock = tmp_path / ".lock"
    with runlock.hold(lock):
        code = f"from autoapply import runlock; import pathlib; print(runlock.held(pathlib.Path({str(lock)!r})))"
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout
    assert out.strip() == "True"
