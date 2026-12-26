# SPDX-License-Identifier: MIT
"""Copy and Schedule share the successful output of one run in queue order."""

from pathlib import Path

from tests_qt.test_window import image


def test_links_only_retry_uses_new_folder_without_repeating_saved_files(
    window, qtbot, tmp_path, monkeypatch
):
    from modules.ui_qt import uploads

    path = image(tmp_path, "one.png")
    window.view.add_group("Album", [path], {})
    window.host.links.setChecked(True)
    original = uploads.write_new_text_file

    def write(folder, stem, tail, text):
        if Path(folder) == tmp_path / "output" and tail == "_links.txt":
            raise OSError("no space left")
        return original(folder, stem, tail, text)

    monkeypatch.setattr(uploads, "write_new_text_file", write)
    window.start()
    window.uploads.manager.finish(path)
    qtbot.waitUntil(lambda: not window.uploads.busy)
    assert window.uploads.unsaved[0].part == "links"
    (first,) = window.uploads.files
    window.output_dir.setText(str(tmp_path / "new"))
    window.save_button.click()
    assert not window.uploads.unsaved and window.uploads.files == [first]
    assert len(window.uploads.manager.runs) == 1
    assert len(list((tmp_path / "history").glob("*.txt"))) == 1
    (links,) = window.uploads.run.links
    assert Path(links).parent == tmp_path / "new"
    assert "one.png" in Path(links).read_text(encoding="utf-8")


def test_reverse_completion_preserves_queue_order_even_after_recovery(window, qtbot, tmp_path):
    paths = [image(tmp_path, f"{name}.png") for name in ("first", "middle", "bad", "last")]
    window.view.add_group("First", paths[:1], {})
    middle = window.view.add_group("Middle", paths[1:3], {})
    window.view.add_group("Last", paths[3:], {})
    window.start()
    manager = window.uploads.manager
    manager.finish(paths[3])
    qtbot.waitUntil(lambda: len(window.uploads.files) == 1)
    manager.finish(paths[1])
    manager.event("status", paths[2], "Failed")
    manager.finish(paths[0])
    qtbot.waitUntil(lambda: not window.uploads.busy)
    first, last = window.uploads.texts
    assert "first.png" in first and "last.png" in last
    assert "clipboard" not in window.feedback.results.toPlainText()
    window.uploads.run.copied = True
    model = window.view.model()
    window.view.setCurrentIndex(model.index(1, 0, model.index(1, 0)))
    window.remove.click()
    assert not middle.batch.progress.unsuccessful
    assert window.uploads.texts[::2] == [first, last]
    assert "middle.png" in window.uploads.texts[1]
    assert window.uploads.run.copied is None
    assert "clipboard" not in window.feedback.results.toPlainText()


def test_recovered_output_from_earlier_upload_stays_out_of_new_schedule(window, qtbot, tmp_path):
    old, bad, new = [image(tmp_path, f"{name}.png") for name in ("old", "bad", "new")]
    window.view.add_group("Older", [old, bad], {})
    window.start()
    manager = window.uploads.manager
    manager.finish(old)
    manager.event("status", bad, "Failed")
    qtbot.waitUntil(lambda: not window.uploads.busy)
    window.view.add_group("New", [new], {})
    window.start()
    manager.finish(new)
    qtbot.waitUntil(lambda: not window.uploads.busy)
    model = window.view.model()
    window.view.setCurrentIndex(model.index(1, 0, model.index(0, 0)))
    window.remove.click()
    (output,) = window.uploads.texts
    assert "new.png" in output and "old.png" not in output
    (current,) = window.uploads.files
    assert Path(current).name.startswith("New")
    restored = [p for p in (tmp_path / "output").glob("Older*") if not p.stem.endswith("_FAILED")]
    assert len(restored) == 1 and "old.png" in restored[0].read_text(encoding="utf-8")
