"""Golden parity: recomputed scenario hashes must match tests/golden_parity.txt exactly.

If this fails, do NOT regenerate the golden file to make it pass -- report the
first differing run instead.
"""

from pathlib import Path

from mm.parity import golden_lines

GOLDEN = Path(__file__).parent / "golden_parity.txt"


def test_parity_matches_golden():
    expected = GOLDEN.read_text().splitlines()
    got = golden_lines()
    if got != expected:
        for i, (g, e) in enumerate(zip(got, expected)):
            if g != e:
                raise AssertionError(
                    f"first differing parity run at line {i}:\n  got:      {g}\n  expected: {e}")
        raise AssertionError(f"parity line count differs: got {len(got)}, expected {len(expected)}")
