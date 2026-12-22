import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _load_root_launcher():
    launcher_path = ROOT / "main.py"
    spec = importlib.util.spec_from_file_location(
        "root_main_launcher",
        launcher_path,
    )
    launcher = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(launcher)
    return launcher


def test_root_main_py_launches_frontend_entrypoint(monkeypatch):
    launcher = _load_root_launcher()

    calls = {}

    def fake_chdir(path):
        calls["cwd"] = Path(path)

    def fake_run_path(path, run_name):
        calls["path"] = Path(path)
        calls["run_name"] = run_name

    monkeypatch.setattr(launcher.os, "chdir", fake_chdir)
    monkeypatch.setattr(launcher.runpy, "run_path", fake_run_path)
    monkeypatch.setattr(launcher.sys, "path", sys.path.copy())
    monkeypatch.setattr(launcher.sys, "argv", ["main.py", "--ui", "qt", "--", "test folder"])
    monkeypatch.setattr(launcher, "_frontend_runtime_problem", lambda: None)

    launcher.main()

    assert calls["cwd"] == ROOT / "frontend"
    assert calls["path"] == ROOT / "frontend" / "main.py"
    assert calls["run_name"] == "__main__"
    assert launcher.sys.argv == [
        str(ROOT / "frontend" / "main.py"),
        "--",
        str(Path.cwd() / "test folder"),
    ]


def test_root_main_py_relaunches_repo_venv_when_frontend_dependency_is_missing(
    tmp_path,
    monkeypatch,
):
    launcher = _load_root_launcher()
    repo_root = tmp_path / "source directory"
    repo_root.mkdir()
    launcher_path = repo_root / "main.py"
    launcher_path.write_text("# launcher", encoding="utf-8")
    venv_python = launcher._repo_venv_python(repo_root)
    venv_python.parent.mkdir(parents=True)
    venv_python.write_text("", encoding="utf-8")
    calls = {}

    def fake_execv(path, argv):
        calls["path"] = path
        calls["argv"] = argv
        raise RuntimeError("execv called")

    monkeypatch.setattr(
        launcher,
        "_frontend_runtime_problem",
        lambda: "PySide6 is missing",
    )
    monkeypatch.setattr(launcher.os, "execv", fake_execv)
    monkeypatch.setattr(launcher.sys, "argv", ["main.py", "--", "first album"])
    monkeypatch.setattr(launcher.sys, "executable", str(repo_root / "python.exe"))

    with pytest.raises(RuntimeError, match="execv called"):
        launcher._relaunch_with_repo_venv_if_needed(repo_root, launcher_path)

    assert calls["path"] == str(venv_python)
    paths = [str(venv_python), str(launcher_path)]
    if sys.platform == "win32":
        assert calls["argv"] == [*(f'"{p}"' for p in paths), "--", '"first album"']
    else:
        assert calls["argv"] == [*paths, "--", "first album"]


def test_root_launcher_reports_missing_pyside(monkeypatch, tmp_path):
    launcher = _load_root_launcher()
    monkeypatch.setattr(launcher, "find_spec", lambda _: None)
    with pytest.raises(RuntimeError, match=r"PySide6.*requirements\.txt"):
        launcher._relaunch_with_repo_venv_if_needed(tmp_path, tmp_path / "main.py")


def test_platform_scripts_delegate_to_shared_packaging():
    for name in ("build_uploader.bat", "build.sh"):
        script = (ROOT / name).read_text(encoding="utf-8").replace("\\", "/")
        assert "scripts/maintenance/package_app.py" in script
        assert "-m PyInstaller" not in script
        assert "tkinter" not in script.lower()
    windows = (ROOT / "build_uploader.bat").read_text(encoding="utf-8")
    assert "taskkill /F /IM" in windows
    assert "Closing running %APP_NAME%.exe before rebuild" in windows


def test_ci_code_quality_runs_black_and_pins_tools():
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    security = (ROOT / ".github" / "workflows" / "security.yml").read_text(encoding="utf-8")

    assert "black==26.10.1" in ci
    assert "black --check ." in ci
    assert "golangci-lint@v2.15.0" in ci
    assert "gosec@v2.30.0" in security
    assert "bandit[sarif]==1.9.4" in security
    assert "@latest" not in ci
    assert "@latest" not in security


def test_makefile_delegates_packaging_to_shared_script():
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")

    assert "scripts/maintenance/package_app.py" in makefile
    assert '--add-data "../$(GO_OUTPUT)' not in makefile


def test_build_entrypoints_use_short_app_name_in_titles():
    for relative_path in ["build_uploader.bat", "build.sh", "Makefile"]:
        source = (ROOT / relative_path).read_text(encoding="utf-8")

        assert "Connie's Uploader Ultimate" not in source


def test_release_workflow_uses_shared_package_verification():
    workflow_path = ROOT / ".github" / "workflows" / "release.yml"
    workflow = workflow_path.read_text(encoding="utf-8")

    assert workflow.count("python scripts/maintenance/package_app.py") == 3
    package_script = (ROOT / "scripts/maintenance/package_app.py").read_text(encoding="utf-8")
    assert "packaging/desktop.spec" in package_script
    assert (ROOT / "packaging/desktop.spec").is_file()
    assert "verify_package(CArchiveReader" in package_script
    assert workflow.count("cache-dependency-path: backend/go.sum") >= 3
    assert workflow.count("cache-dependency-path: frontend/requirements.txt") >= 3


def test_installed_ui_is_qt_only():
    requirements = (ROOT / "frontend/requirements.txt").read_text(encoding="utf-8").lower()
    assert "pyside6-essentials==" in requirements
    assert "pytest-qt==" in requirements
    for obsolete in ("customtkinter", "tkinterdnd2", "pyperclip", "pystray", "pillow"):
        assert obsolete not in requirements
    assert not (ROOT / "packaging/pyinstaller_hooks/hook-customtkinter.py").exists()


def test_cleanup_helper_covers_generated_artifacts_and_user_data():
    cleanup_path = ROOT / "scripts" / "maintenance" / "clean_generated.py"
    cleanup = cleanup_path.read_text(encoding="utf-8")
    gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8")

    for artifact in [
        "build",
        "dist",
        "htmlcov",
        ".coverage",
        "uploader.exe",
        "crash_log*.log",
    ]:
        assert artifact in cleanup

    assert "--include-output" in cleanup
    assert "--include-user-data" in cleanup
    assert "ConniesUploader.exe" in cleanup
    assert "taskkill" in cleanup
    assert "Output/" in gitignore
    assert "user_settings.json" in gitignore
    assert "user_templates.json" in gitignore


def test_dead_modules_are_gone():
    removed = [
        ROOT / "frontend" / "modules" / "controller.py",
        ROOT / "frontend" / "tests" / "test_controller.py",
        ROOT / "frontend" / "modules" / "validation.py",
        ROOT / "frontend" / "tests" / "test_validation.py",
        ROOT / "archive",
        ROOT / "VGPost.txt",
    ]
    assert [str(path) for path in removed if path.exists()] == []

    modules_dir = ROOT / "frontend" / "modules"
    stale_imports = []
    for source in modules_dir.rglob("*.py"):
        text = source.read_text(encoding="utf-8")
        if "modules.controller" in text or "from .controller" in text:
            stale_imports.append(str(source))
        if "modules.validation" in text or "from .validation" in text:
            stale_imports.append(str(source))
    assert stale_imports == []


def test_version_strings_agree():
    import re

    from modules import config
    from modules.plugin_manager import PluginManager

    expected = "4.0.0"
    assert config.APP_VERSION == expected
    assert f"VERSION := {expected}" in (ROOT / "Makefile").read_text(encoding="utf-8")
    assert f'VERSION="{expected}"' in (ROOT / "build.sh").read_text(encoding="utf-8")
    assert f'set "VERSION={expected}"' in (ROOT / "build_uploader.bat").read_text(encoding="utf-8")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert f"badge/app-v{expected}-" in readme
    assert f"### v{expected}" in readme
    changelog = (ROOT / "docs" / "CHANGELOG.md").read_text(encoding="utf-8")
    assert re.search(rf"^## \[{re.escape(expected)}\] - 2026-12-21$", changelog, re.MULTILINE)
    assert (ROOT / "docs" / "releases" / f"RELEASE_NOTES_v{expected}.md").is_file()
    plugins = PluginManager().get_all_plugins()
    assert len(plugins) == 6
    for plugin in plugins:
        assert plugin.metadata.get("version") == expected, plugin.id


def test_transport_contract_documents_cancel_and_flags():
    contract = (ROOT / "docs" / "TRANSPORT_CONTRACT.md").read_text(encoding="utf-8")
    for term in (
        "batch_id",
        '"cancel"',
        "per-file",
        "Cancelled",
        "literal_values",
        "timeout_seconds",
        "reset_cookies",
        "batch_complete",
    ):
        assert term in contract, term


def test_upload_size_limit_is_shared_by_python_go_and_contract():
    import re

    from modules import config

    validate_go = (ROOT / "backend" / "core" / "validate.go").read_text(encoding="utf-8")
    match = re.search(r"MaxUploadFileSize\s*=\s*(\d+)\s*\*\s*1024\s*\*\s*1024", validate_go)
    assert match, "backend/core/validate.go must export MaxUploadFileSize as N * 1024 * 1024"
    go_limit = int(match.group(1)) * 1024 * 1024

    assert config.MAX_FILE_SIZE == go_limit == 100 * 1024 * 1024

    contract = (ROOT / "docs" / "TRANSPORT_CONTRACT.md").read_text(encoding="utf-8")
    assert "MaxUploadFileSize" in contract
    assert "config.MAX_FILE_SIZE" in contract
    assert "104,857,600 bytes" in contract


def test_the_session_request_pool_covers_every_parser_and_the_login():
    # Each parser thread and the dispatch thread (session open, then the
    # host's login) wait on at most one session request at a time; with at
    # least that many session workers, none of them waits for a worker and
    # sees its deadline pass in the queue.
    import re

    from modules.upload_manager import POST_PROCESS_WORKERS

    main_go = (ROOT / "backend" / "main.go").read_text(encoding="utf-8")
    match = re.search(r"const sessionRequestWorkerCount = (\d+)", main_go)
    assert match, "backend/main.go must define sessionRequestWorkerCount"
    assert int(match.group(1)) >= POST_PROCESS_WORKERS + 1
