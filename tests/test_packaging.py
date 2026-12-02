from chesttracker.paths import project_root
from chesttracker.selfcheck import run_self_check


def test_self_check_passes():
    assert run_self_check() == 0


def test_readme_and_windows_launchers():
    root = project_root()
    readme = (root / "README.md").read_text(encoding="utf-8")
    run = (root / "run.bat").read_text(encoding="utf-8")
    build = (root / "build-exe.bat").read_text(encoding="utf-8")
    for phrase in ("run.bat", "build-exe.bat", "Borderless", "F4", "F6", "30"):
        assert phrase in readme
    assert "venv" in run
    assert "requirements.txt" in run
    assert "pyinstaller" in build.lower()
