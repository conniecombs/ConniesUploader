# Performance Benchmarks

The benchmark scripts live in the repository's `benchmarks/` directory. This page documents how to run and interpret them.

## Available Benchmarks

### 1. File Operations Benchmarks (`bench_file_operations.py`)
Tests the performance of file scanning, validation, and processing operations:
- File size validation
- File extension validation
- Filename sanitization
- Directory scanning (various file counts)
- Nested directory scanning

### 2. Image Processing Benchmarks (`bench_image_processing.py`)
The Qt benchmark uses generated JPEGs at 800×600, 1920×1080 and 3840×2160.
It measures full decoding, proportional thumbnails within 100×100 pixels,
resizing to 800×600 and batches of 10, 50 and 100 images. Full decode
timings include reading the pixels. Establish a fresh baseline before
comparing them with earlier measurements that only opened the file.

### 3. Upload Progress (`bench_upload_progress.py`)

The offline benchmark records successful results and completion events in
the app's upload batches. It covers single groups of 25, 500 and 1,000 files,
plus 1,000 files split across 20 groups. Each batch must finish with the
expected number of results.

### 4. PySide6 queue (`benchmarks/ui_compare`)

The Qt workload generates PNG previews in memory and measures the actual
queue's import time, input delay, memory use and progress updates. Run the
following commands from the repository root. See the [original queue
comparison](UI_COMPARISON.md) for historical results.

```bash
python -m pip install -r benchmarks/ui_compare/requirements.txt
python -m benchmarks.ui_compare.compare --repeat 1
```

## Running Benchmarks

Run from the repository root with the dependencies in `frontend/requirements.txt` installed.

### Run All Benchmarks
```bash
# Run file operations benchmarks
python benchmarks/bench_file_operations.py

# Run image processing benchmarks
python benchmarks/bench_image_processing.py

# Run five trials per upload progress case
python benchmarks/bench_upload_progress.py --repeat 5
```

### Run Individual Benchmarks
```bash
# From project root
python -m benchmarks.bench_file_operations
python -m benchmarks.bench_image_processing
python -m benchmarks.bench_upload_progress --repeat 5
```

## Understanding Results

Upload progress reports file count, group count and median processing time in
milliseconds. Compare timings on the same machine. The timing excludes
setup, rendering, network transfers and output writes.

The file and image benchmarks report throughput.
```
benchmark_name                           | iterations | total_time | avg_time/op | ops/sec
---------------------------------------- | ---------- | ---------- | ----------- | ----------
validate_file_size                       |  10000 ops |   0.1234s |   0.0123ms/op |  81037.21 ops/sec
```

### Key Metrics

- **iterations**: Number of times the operation was repeated
- **total_time**: Total time for all iterations (seconds)
- **avg_time/op**: Average time per operation (milliseconds)
- **ops/sec**: Operations per second (throughput)

### Performance Baselines

These benchmarks establish performance baselines to:
1. Track performance over time
2. Identify performance regressions
3. Compare optimization strategies
4. Validate performance improvements

## Adding New Benchmarks

To add a new benchmark:

1. Create a new file `bench_<category>.py`
2. Import the `BenchmarkResult` class or create your own
3. Write benchmark functions following the existing pattern
4. Update this README with the new benchmark information

### Example Benchmark Function

```python
def bench_my_operation():
    """Benchmark description."""
    print("\\n" + "=" * 100)
    print("MY OPERATION BENCHMARKS")
    print("=" * 100)

    iterations = 1000
    start = time.perf_counter()
    for _ in range(iterations):
        # Your operation here
        my_function()
    end = time.perf_counter()

    total_time = end - start
    avg_time = total_time / iterations
    ops_per_sec = iterations / total_time

    result = BenchmarkResult(
        name="my_operation",
        iterations=iterations,
        total_time=total_time,
        avg_time=avg_time,
        ops_per_sec=ops_per_sec
    )
    print(result)
```

## CI/CD Integration

To track performance over time, consider:
- Running benchmarks in CI/CD
- Storing results in artifacts
- Comparing against baseline metrics
- Setting performance regression thresholds

## Notes

- Benchmarks use temporary files and directories
- All test data is automatically cleaned up
- Results may vary based on system resources
- Run benchmarks multiple times for consistent results
- Avoid running benchmarks during heavy system load
