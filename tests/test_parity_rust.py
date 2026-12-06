"""Rust parity modes must reproduce the Python golden hashes exactly (45/45 each).

Skips only when mm_rustext is not importable; in an image with the extension
built this test must run (0 skipped) — see the Docker gate in RUST_EVIDENCE.md.
"""

from pathlib import Path

import pytest

pytest.importorskip("mm_rustext")

from mm.parity import compute_hashes  # noqa: E402

GOLDEN = Path(__file__).parent / "golden_parity.txt"


def _golden():
    out = {}
    for line in GOLDEN.read_text().splitlines():
        scen, name, seed, digest = line.split("\t")
        out[(scen, name, int(seed))] = digest
    return out


@pytest.mark.parametrize("mode", ["rust_monitor", "rust_as", "rust_full"])
def test_rust_parity_modes_match_golden(mode):
    golden = _golden()
    got = compute_hashes(mode=mode)
    assert set(got) == set(golden)
    for key in sorted(golden):
        assert got[key] == golden[key], f"first mismatch mode={mode} run={key}: got {got[key]} want {golden[key]}"
