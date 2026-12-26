# SPDX-License-Identifier: MIT
"""Check the common workload and the delay calculation independently of a UI."""

import pytest
from PySide6.QtCore import QSize
from PySide6.QtGui import QImage

from benchmarks import bench_image_processing
from benchmarks.ui_compare import compare


def test_jpeg_workload_decodes_full_size_and_proportional_preview(tmp_path):
    path = bench_image_processing.create_test_image(tmp_path / "example.jpg", (400, 300))
    assert bench_image_processing.read_image(path).size() == QSize(400, 300)
    assert bench_image_processing.read_image(path, thumbnail=True).size() == QSize(100, 75)


def test_jpeg_workload_rejects_unreadable_input(tmp_path):
    with pytest.raises(OSError, match="Could not read"):
        bench_image_processing.read_image(tmp_path / "missing.jpg")


def test_probe_counts_deadlines_missed_while_the_gui_is_busy(monkeypatch):
    clock = iter([0.0, 0.021, 0.021, 0.021])
    monkeypatch.setattr(compare, "perf_counter", lambda: next(clock))

    class Gui:
        def pump(self):
            pass

        def send_probe(self, callback):
            callback()

    probes = compare.Probes(Gui())
    assert probes.flush() == 21
    assert probes.delays == pytest.approx([0.021, 0.016, 0.011, 0.006, 0.001])
    assert probes.p95() == 21


def test_same_previews_and_replay_for_each_queue():
    groups, thumbnails = compare.workload(24, 2)
    assert [len(paths) for paths in groups.values()] == [12, 12]
    assert len(thumbnails) == len(set(thumbnails.values())) == 24
    for i, data in enumerate(thumbnails.values()):
        image = QImage.fromData(data, "PNG")
        assert image.size() == QSize(40, 40)
        assert image.pixelColor(0, 0).getRgb() == (i, (i * 97) % 256, 0, 255)
    assert (groups, thumbnails) == compare.workload(24, 2)
    bursts = list(compare.events(list(thumbnails)))
    assert [len(burst) for burst in bursts] == [50, 50, 20]
    for path in thumbnails:
        assert [(kind, value) for batch in bursts for kind, p, value in batch if p == path] == [
            ("prog", 0.25),
            ("prog", 0.75),
            ("status", "Uploaded"),
            ("result", compare.link(path)),
            ("status", "Done"),
        ]
