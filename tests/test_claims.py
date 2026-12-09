"""The claims guard must pass on the real README and fail on each kind of damage."""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import check_claims  # noqa: E402

README = (ROOT / "README.md").read_text()


def inject(text: str, old: str, new: str) -> str:
    out = text.replace(old, new, 1)
    assert out != text, f"injection did nothing: {old!r} not found"
    return out


def test_guard_passes_on_real_readme():
    assert check_claims.check(README) == []


def test_guard_catches_deleted_disclaimer():
    bad = inject(README, "not affiliated with, reviewed by, or endorsed by any employer", "unaffiliated")
    assert any("required statement" in e for e in check_claims.check(bad))


def test_guard_catches_edited_number():
    bad = inject(README, "| Phoenix | hot-dry |", "| Phoenix | hot-dry (edited) |")
    assert any("findings block differs" in e for e in check_claims.check(bad))


def test_guard_catches_overclaim():
    bad = inject(README, "## Method", "This proves the thesis.\n\n## Method")
    assert any("overclaim" in e for e in check_claims.check(bad))


def test_guard_ignores_mentions_inside_code():
    ok = inject(README, "## Method", "The guard bans `proves` in prose.\n\n## Method")
    assert check_claims.check(ok) == []
