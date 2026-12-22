"""Claims guard. Exits non-zero if the README drifts from results or drops a safeguard.

Checks
  1. The findings block in README.md equals what tools/findings.py renders from results/.
  2. Required statements are present (independence disclaimer, scope conditions, prior art).
  3. No overclaiming outside code spans.
  4. No employer or internal-document markers anywhere in tracked text files.
Text is whitespace-normalized before matching, because wrapped markdown splits phrases.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import findings  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]

REQUIRED = [
    "independent personal project",
    "not affiliated with, reviewed by, or endorsed by any employer",
    "public data and synthetic models only",
    "no non-public, proprietary, customer, or utility-internal data",
    "typical-year",
    "not height-corrected",
    "NREL",
    "INL",
    "CC BY-SA 4.0",
    "log-law",
    "cannot separate",
    "perfect ambient forecast",
    "controlled experiment",
    "set after seeing",
    "not any line's actual flow",
    "never saw",
    "imputation upstream",
    "design ranges set",
    "pre-stated cross-track test fails",
    "not from a real secondary network",
    "is a sensitivity, not a stated limit for distribution transformers",
    "is a reporting bin, not a clearance standard",
]
FORBIDDEN_CLAIMS = ["proves", "for the first time", "novel finding", "we discovered", "always unsafe", "never unsafe",
                    "validated against measured", "measured conductor temperatures show"]
# Assembled from parts so this file does not trip its own scan.
EMPLOYER_MARKERS = ["P" + "PL", "Penn" + "sylvania", "internal " + "use only", "confid" + "ential"]
SCAN_SUFFIXES = {".md", ".py", ".toml", ".cff", ".yml", ".yaml", ".txt", ".csv", ".json"}
SELF = {Path(__file__).resolve()}


def normalize(text: str) -> str:
    text = re.sub(r"^>\s?", "", text, flags=re.M)
    return re.sub(r"\s+", " ", text).strip()


def strip_code(text: str) -> str:
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    return re.sub(r"`[^`]*`", " ", text)


def check(readme: str, root: Path = ROOT) -> list[str]:
    errors = []
    try:
        a = readme.index(findings.BEGIN)
        b = readme.index(findings.END) + len(findings.END)
        if readme[a:b] != findings.render():
            errors.append("README findings block differs from results/ (run: python tools/findings.py --write)")
    except ValueError:
        errors.append("README findings markers missing")
    flat = normalize(readme)
    for phrase in REQUIRED:
        if phrase.lower() not in flat.lower():
            errors.append(f"required statement missing: {phrase!r}")
    prose = normalize(strip_code(readme)).lower()
    for phrase in FORBIDDEN_CLAIMS:
        if phrase in prose:
            errors.append(f"overclaim in README prose: {phrase!r}")
    for p in root.rglob("*"):
        if (not p.is_file() or p.suffix not in SCAN_SUFFIXES or p.resolve() in SELF
                or any(part.startswith(".") and part not in {".github"} for part in p.relative_to(root).parts)
                or "LICENSES" in p.parts or p.name == "LICENSE"):
            continue
        text = p.read_text(errors="ignore")
        for m in EMPLOYER_MARKERS:
            if re.search(rf"\b{re.escape(m)}\b", text, flags=re.I if " " in m else 0):
                errors.append(f"employer or internal marker {m!r} in {p.relative_to(root)}")
    return errors


def check_paper(root: Path = ROOT) -> list[str]:
    """The manuscript must match what tools/build_paper.py renders now, and carry no overclaim."""
    path = root / "paper" / "manuscript.md"
    if not path.exists():
        return []
    import build_paper
    errors = []
    text = path.read_text()
    if text != build_paper.build():
        errors.append("paper/manuscript.md differs from results/ (run: python tools/build_paper.py)")
    prose = normalize(strip_code(text)).lower()
    for phrase in FORBIDDEN_CLAIMS:
        if phrase in prose:
            errors.append(f"overclaim in manuscript prose: {phrase!r}")
    for phrase in ("not peer reviewed", "independently", "does not represent the views of any employer"):
        if phrase not in prose:
            errors.append(f"manuscript statement missing: {phrase!r}")
    return errors


if __name__ == "__main__":
    errs = check((ROOT / "README.md").read_text()) + check_paper()
    for e in errs:
        print("FAIL:", e)
    print("claims check:", "FAILED" if errs else "OK")
    sys.exit(1 if errs else 0)
