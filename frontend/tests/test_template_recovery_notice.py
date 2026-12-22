"""The template recovery notice describes what actually happened."""

from types import SimpleNamespace
from modules.ui_qt.diagnostics import recovery_details


def _show(issue):
    store = SimpleNamespace(get_recovery_issue=lambda: None)
    templates = SimpleNamespace(get_recovery_issue=lambda: issue)
    return recovery_details(store, templates).splitlines()


def test_skipped_entries_notice_does_not_claim_defaults_were_restored():
    issue = {
        "filepath": "/x/templates.json",
        "backup_path": "/x/templates.json.broken-1.bak",
        "error": "Skipped 1 saved template(s) whose content is not text: Mine.",
        "message": (
            "Some saved templates could not be loaded and were skipped. "
            "The other templates were kept and the original file was preserved."
        ),
    }
    texts = _show(issue)
    assert issue["message"] in texts
    assert not any("restored the built-in templates" in text for text in texts)


def test_unreadable_file_notice_keeps_its_message():
    issue = {
        "filepath": "/x/templates.json",
        "backup_path": "",
        "error": "Expecting value",
        "message": "Saved templates could not be loaded. Defaults were restored and the broken file was preserved.",
    }
    texts = _show(issue)
    assert issue["message"] in texts
