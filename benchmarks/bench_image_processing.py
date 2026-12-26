# SPDX-License-Identifier: MIT
# Copyright (c) 2025 conniecombs

"""
Benchmarks for image processing operations including thumbnail generation.
"""

import tempfile
import time
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage, QImageReader


class BenchmarkResult:
    """Stores benchmark results."""

    def __init__(
        self, name: str, iterations: int, total_time: float, avg_time: float, ops_per_sec: float
    ):
        self.name = name
        self.iterations = iterations
        self.total_time = total_time
        self.avg_time = avg_time
        self.ops_per_sec = ops_per_sec

    def __str__(self):
        return (
            f"{self.name:40s} | "
            f"{self.iterations:6d} ops | "
            f"{self.total_time:8.4f}s | "
            f"{self.avg_time * 1000:8.4f}ms/op | "
            f"{self.ops_per_sec:10.2f} ops/sec"
        )


def create_test_image(path: Path, size: tuple = (1920, 1080)) -> Path:
    """Create a test image file."""
    img = QImage(*size, QImage.Format_RGB32)
    img.fill(QColor(73, 109, 137))
    if not img.save(str(path), "JPEG", 95):
        raise OSError(f"Could not create test image {path}")
    return path


def read_image(path: Path, *, thumbnail: bool = False) -> QImage:
    """Decode a JPEG or request a scaled preview as the Qt importer does."""
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    if thumbnail:
        size = reader.size()
        size.scale(100, 100, Qt.KeepAspectRatio)
        reader.setScaledSize(size)
    image = reader.read()
    if image.isNull():
        raise OSError(f"Could not read {path}: {reader.errorString()}")
    return image


def bench_qt_operations():
    """Benchmark Qt image operations."""
    print("\n" + "=" * 100)
    print("QT IMAGE OPERATIONS BENCHMARKS")
    print("=" * 100)

    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir_path = Path(tmpdir)

        # Create test images of different sizes
        test_images = {
            "small": create_test_image(tmpdir_path / "small.jpg", (800, 600)),
            "medium": create_test_image(tmpdir_path / "medium.jpg", (1920, 1080)),
            "large": create_test_image(tmpdir_path / "large.jpg", (3840, 2160)),
        }

        for size_name, img_path in test_images.items():
            # Benchmark image loading
            iterations = 100
            start = time.perf_counter()
            for _ in range(iterations):
                read_image(img_path)
            end = time.perf_counter()

            total_time = end - start
            avg_time = total_time / iterations
            ops_per_sec = iterations / total_time if total_time > 0 else 0

            result = BenchmarkResult(
                name=f"load_image_{size_name}",
                iterations=iterations,
                total_time=total_time,
                avg_time=avg_time,
                ops_per_sec=ops_per_sec,
            )
            print(result)

            # Benchmark thumbnail generation
            iterations = 100
            start = time.perf_counter()
            for _ in range(iterations):
                read_image(img_path, thumbnail=True)
            end = time.perf_counter()

            total_time = end - start
            avg_time = total_time / iterations
            ops_per_sec = iterations / total_time if total_time > 0 else 0

            result = BenchmarkResult(
                name=f"thumbnail_{size_name}",
                iterations=iterations,
                total_time=total_time,
                avg_time=avg_time,
                ops_per_sec=ops_per_sec,
            )
            print(result)

            # Benchmark image resizing
            iterations = 100
            start = time.perf_counter()
            for _ in range(iterations):
                read_image(img_path).scaled(800, 600, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
            end = time.perf_counter()

            total_time = end - start
            avg_time = total_time / iterations
            ops_per_sec = iterations / total_time if total_time > 0 else 0

            result = BenchmarkResult(
                name=f"resize_{size_name}",
                iterations=iterations,
                total_time=total_time,
                avg_time=avg_time,
                ops_per_sec=ops_per_sec,
            )
            print(result)


def bench_batch_operations():
    """Benchmark batch image processing operations."""
    print("\n" + "=" * 100)
    print("BATCH IMAGE PROCESSING BENCHMARKS")
    print("=" * 100)

    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir_path = Path(tmpdir)

        # Create multiple test images
        batch_sizes = [10, 50, 100]

        for batch_size in batch_sizes:
            images = []
            for i in range(batch_size):
                img_path = tmpdir_path / f"batch_{i}.jpg"
                create_test_image(img_path, (1920, 1080))
                images.append(img_path)

            # Benchmark batch loading
            iterations = max(1, 10 // (batch_size // 10))  # Fewer iterations for larger batches
            start = time.perf_counter()
            for _ in range(iterations):
                for img_path in images:
                    read_image(img_path)
            end = time.perf_counter()

            total_time = end - start
            avg_time = total_time / iterations
            ops_per_sec = iterations / total_time if total_time > 0 else 0

            result = BenchmarkResult(
                name=f"batch_load_{batch_size}_images",
                iterations=iterations,
                total_time=total_time,
                avg_time=avg_time,
                ops_per_sec=ops_per_sec,
            )
            print(result)

            # Benchmark batch thumbnail generation
            start = time.perf_counter()
            for _ in range(iterations):
                for img_path in images:
                    read_image(img_path, thumbnail=True)
            end = time.perf_counter()

            total_time = end - start
            avg_time = total_time / iterations
            ops_per_sec = iterations / total_time if total_time > 0 else 0

            result = BenchmarkResult(
                name=f"batch_thumbnail_{batch_size}_images",
                iterations=iterations,
                total_time=total_time,
                avg_time=avg_time,
                ops_per_sec=ops_per_sec,
            )
            print(result)


def main():
    """Run all image processing benchmarks."""
    print("\n")
    print("╔" + "=" * 98 + "╗")
    print("║" + " " * 20 + "CONNIE'S UPLOADER - IMAGE PROCESSING BENCHMARKS" + " " * 31 + "║")
    print("╚" + "=" * 98 + "╝")

    bench_qt_operations()
    bench_batch_operations()

    print("\n" + "=" * 100)
    print("BENCHMARKS COMPLETE")
    print("=" * 100 + "\n")


if __name__ == "__main__":
    main()
