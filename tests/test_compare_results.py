"""The CI drift check must ignore how a file was compressed and still catch changed numbers."""

import gzip
import io
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import compare_results  # noqa: E402

CSV = b"unit,ratio,label\na,1.2345,x\nb,0.9876,y\n"


def gz(data: bytes, level: int) -> bytes:
    buf = io.BytesIO()
    with gzip.GzipFile(filename="t.csv", mode="wb", fileobj=buf, compresslevel=level, mtime=0) as f:
        f.write(data)
    return buf.getvalue()


def test_same_csv_compressed_differently_is_not_drift():
    a, b = gz(CSV, 1), gz(CSV, 9)
    assert a != b  # the bytes differ, as they do between zlib builds
    assert compare_results.diff_file("results/t.csv.gz", a, b, 2e-4) == []


def test_changed_number_inside_gzipped_csv_is_drift():
    changed = CSV.replace(b"0.9876", b"0.9990")
    out = compare_results.diff_file("results/t.csv.gz", gz(CSV, 6), gz(changed, 6), 2e-4)
    assert out and out[0].startswith("ratio:")


def test_floating_noise_inside_gzipped_csv_is_tolerated():
    noisy = CSV.replace(b"1.2345", b"1.23451")
    assert compare_results.diff_file("results/t.csv.gz", gz(CSV, 6), gz(noisy, 6), 2e-4) == []


def test_committed_generation_table_matches_itself_recompressed():
    real = (ROOT / "results" / "generation_units.csv.gz").read_bytes()
    again = gz(gzip.decompress(real), 1)
    assert again != real
    assert compare_results.diff_file("results/generation_units.csv.gz", real, again, 2e-4) == []


def test_other_files_still_compared_exactly():
    assert compare_results.diff_file("results/x.txt", b"a", b"b", 2e-4) == ["bytes differ"]
