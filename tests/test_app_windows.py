"""The Windows parts of the desktop app (Phase 4.1), checked on any system with fakes: the Run-key login item, the
console program for steps, no console windows from the tray, the tray module. The real Windows run is the
desktop-windows CI job."""
import subprocess
import sys
import types
from pathlib import Path

import pytest

from autoapply import app, daily


# ---------- start at login: the per-user Run key ----------

class FakeReg(types.ModuleType):
    HKEY_CURRENT_USER = "HKCU"
    REG_SZ = 1

    def __init__(self):
        super().__init__("winreg")
        self.values = {}

    class _Key:
        def __init__(self, reg, path):
            self.reg, self.path = reg, path

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def OpenKey(self, root, path):  # noqa: N802  (winreg's names)
        return self._Key(self, path)

    def CreateKey(self, root, path):  # noqa: N802
        return self._Key(self, path)

    def QueryValueEx(self, key, name):  # noqa: N802
        if (key.path, name) not in self.values:
            raise FileNotFoundError(name)
        return self.values[(key.path, name)], self.REG_SZ

    def SetValueEx(self, key, name, _r, _t, value):  # noqa: N802
        self.values[(key.path, name)] = value

    def DeleteValue(self, key, name):  # noqa: N802
        if (key.path, name) not in self.values:
            raise FileNotFoundError(name)
        del self.values[(key.path, name)]


@pytest.fixture
def windows(monkeypatch):
    reg = FakeReg()
    monkeypatch.setitem(sys.modules, "winreg", reg)
    monkeypatch.setattr(sys, "platform", "win32")
    return reg


def test_login_item_is_a_run_key_value(windows):
    exe = Path(r"C:\Users\Jö Doe\AppData\Local\Programs\jobsearchPal\jobsearchPal.exe")
    assert not app.login_item_on()
    assert app.set_login_item(True, exe) is None
    assert windows.values[(app.RUN_KEY, "jobsearchPal")] == f'"{exe}"' and app.login_item_on()
    app.set_login_item(False, exe)
    assert not app.login_item_on()
    app.set_login_item(False, exe)  # already off: no error
    assert "installed app" in app.set_login_item(True, None)


def test_bundle_path_on_windows_is_the_program():
    assert app.bundle_path(r"C:\Apps\jobsearchPal\jobsearchPal.exe", platform="win32") == Path(r"C:\Apps\jobsearchPal\jobsearchPal.exe")
    assert app.bundle_path(r"C:\Python\python", platform="win32") is None


# ---------- two programs: the tray (no console) and autoapply.exe for steps ----------

def test_steps_run_through_the_console_program(monkeypatch, tmp_path):
    tray, console = tmp_path / "jobsearchPal.exe", tmp_path / "autoapply.exe"
    tray.write_text("")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tray))
    monkeypatch.setattr(sys, "platform", "win32")
    assert daily.self_command() == [str(tray)]  # no console program next to it: itself
    console.write_text("")
    assert daily.self_command() == [str(console)]
    monkeypatch.setattr(sys, "platform", "darwin")
    assert daily.self_command() == [str(tray)]  # the Mac app has one program


def test_the_tray_starts_programs_without_console_windows():
    child = ("import subprocess\nseen = []\n"
             "subprocess.Popen.__init__ = lambda self, *a, **k: seen.append(k.get('creationflags'))\n"
             "from autoapply import app\napp.quiet_children()\napp.quiet_children()\n"
             "subprocess.Popen(['a'])\nsubprocess.Popen(['b'], creationflags=4)\nprint(seen)")
    out = subprocess.run([sys.executable, "-c", child], capture_output=True, text=True,
                         cwd=Path(__file__).resolve().parent.parent)
    assert out.stdout.strip() == "[134217728, 4]", out.stderr  # CREATE_NO_WINDOW, and an explicit flag is kept


def test_tray_win_loads_where_pystray_is():
    pytest.importorskip("pystray")
    from autoapply import tray_win
    assert tray_win.image("needs_you").size == (64, 64)


def test_a_program_without_a_console_logs_to_a_file(tmp_path):
    """jobsearchPal.exe has no console: Python gives it sys.stdout = sys.stderr = None, and uvicorn's logging setup
    raised on that, so the tray program never served (desktop-windows CI, 2026-12-02)."""
    child = ("import sys\nreal = sys.__stdout__\nsys.stdout = None\nsys.stderr = None\n"
             "from pathlib import Path\nfrom autoapply import app\n"
             f"log = app.log_without_console(Path({str(tmp_path)!r}))\n"
             "import uvicorn\nasync def a(scope, receive, send): pass\n"
             "uvicorn.Config(a, log_level='warning')\nprint('to the log')\n"
             "real.write(str(log))\n")
    out = subprocess.run([sys.executable, "-c", child], capture_output=True, text=True,
                         cwd=Path(__file__).resolve().parent.parent)
    assert out.returncode == 0, out.stderr
    log = Path(out.stdout.strip())
    assert log == tmp_path / "data" / "app.log" and "to the log" in log.read_text()


def test_a_program_with_a_console_keeps_it(tmp_path):
    assert app.log_without_console(tmp_path) is None and not (tmp_path / "data" / "app.log").exists()
