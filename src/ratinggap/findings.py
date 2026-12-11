"""Render FINDINGS.md and README.md from their templates in docs/ and results/claims.json.

Placeholders look like {{lines.stations.miami.methods.aar.frac_nonconservative|pct1}}.
Formats: pct0, pct1 (percent), f0, f1, f2 (fixed), x2 (ratio as "1.85x"), m1/m2 (metres),
min (seconds shown as minutes), int.

Two guards run on every render and in the test suite:

* every caveat in REQUIRED_CAVEATS must still be in the template, so a scope
  condition cannot be deleted quietly;
* none of OVERCLAIM_WORDS may appear in FINDINGS.md or README.md outside a
  blockquote, so the prose cannot claim more than the numbers carry.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

PLACEHOLDER = re.compile(r"\{\{([^}|]+)\|([a-z0-9]+)\}\}")

REQUIRED_CAVEATS = (
    "typical meteorological year",
    "not a measurement of any real line",
    "synthetic",
    "station wind is not conductor wind",
    "independent personal project",
)

OVERCLAIM_WORDS = ("proves", "proven", "always unsafe", "guarantee", "dangerous", "will fail")


def fmt(value, spec: str) -> str:
    if spec == "pct0":
        return f"{100 * value:.0f}%"
    if spec == "pct1":
        return f"{100 * value:.1f}%"
    if spec in ("f0", "f1", "f2"):
        return f"{value:.{spec[1]}f}"
    if spec == "x2":
        return f"{value:.2f}x"
    if spec in ("m1", "m2"):
        return f"{value:.{spec[1]}f} m"
    if spec == "min":
        return f"{value / 60:.0f} minutes"
    if spec == "int":
        return f"{int(round(value))}"
    raise ValueError(spec)


def render_text(template: str, claims: dict) -> str:
    def sub(m):
        key, spec = m.group(1).strip(), m.group(2)
        if key not in claims:
            raise KeyError(f"FINDINGS template cites a number that results do not have: {key}")
        return fmt(claims[key], spec)

    return PLACEHOLDER.sub(sub, template)


def check_caveats(template: str) -> list[str]:
    low = template.lower()
    return [c for c in REQUIRED_CAVEATS if c not in low]


def check_overclaims(text: str) -> list[str]:
    hits = []
    for line in text.splitlines():
        if line.lstrip().startswith(">"):
            continue
        low = line.lower()
        hits += [w for w in OVERCLAIM_WORDS if w in low]
    return hits


TEMPLATES = {"docs/FINDINGS.template.md": "FINDINGS.md", "docs/README.template.md": "README.md"}


def render(root: Path) -> dict:
    """Render every template; returns {output path: text}."""
    claims = json.loads((root / "results" / "claims.json").read_text())
    out = {}
    for src, dst in TEMPLATES.items():
        template = (root / src).read_text()
        if dst == "FINDINGS.md":
            missing = check_caveats(template)
            if missing:
                raise SystemExit(f"FINDINGS template lost required caveats: {missing}")
        text = render_text(template, claims)
        bad = check_overclaims(text)
        if bad:
            raise SystemExit(f"{dst} overclaims: {bad}")
        (root / dst).write_text(text)
        out[dst] = text
    return out
