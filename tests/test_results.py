"""The committed results and findings agree with the code and with each other.

Pinned numbers are the headline claims. If a code change moves one of them by
more than the tolerance, the test fails and the findings must be re-read.
"""
import pytest

from ratinggap import findings

PINNED = {
    "track1.ampacity_a": (1025.0, 0.01),
    "lines.stations.greensboro.methods.static.frac_nonconservative": (0.0100, 0.10),
    "lines.stations.miami.methods.static.frac_nonconservative": (0.0023, 0.15),
    "lines.stations.sandpoint.methods.static.frac_nonconservative": (0.0254, 0.10),
    "lines.stations.greensboro.methods.aar.frac_nonconservative": (0.147, 0.05),
    "lines.stations.miami.methods.aar.frac_nonconservative": (0.0526, 0.05),
    "lines.stations.sandpoint.methods.aar.frac_nonconservative": (0.102, 0.05),
    "transformers.stations.greensboro.equal_aging_peak": (1.61, 0.02),
    "transformers.stations.greensboro.hotspot_120_peak": (1.16, 0.02),
}


@pytest.mark.parametrize("key", sorted(PINNED))
def test_headline_numbers(claims, key):
    value, rel = PINNED[key]
    assert claims[key] == pytest.approx(value, rel=rel)


def test_verdict_shape(claims):
    """The verdict is Narrower: L2 and L3 hold everywhere, L1 does not."""
    assert claims["falsify_lines.verdict.L2.holds_everywhere"] is True
    assert claims["falsify_lines.verdict.L3.holds_everywhere"] is True
    assert claims["falsify_lines.verdict.L1.holds_everywhere"] is False
    assert claims["falsify_transformers.verdict.T1_conservative.holds_everywhere"] is True
    assert claims["falsify_transformers.verdict.T2_hotspot_binds.holds_everywhere"] is True


def test_aar_is_worse_than_static_at_every_station(claims):
    for st in ("greensboro", "miami", "sandpoint"):
        aar = claims[f"lines.stations.{st}.methods.aar.frac_nonconservative"]
        static = claims[f"lines.stations.{st}.methods.static.frac_nonconservative"]
        lo = claims[f"lines.stations.{st}.methods.aar.ci95_frac_nonconservative.0"]
        hi = claims[f"lines.stations.{st}.methods.static.ci95_frac_nonconservative.1"]
        assert aar > static and lo > hi, st


@pytest.mark.parametrize("src,dst", sorted(findings.TEMPLATES.items()))
def test_rendered_docs_match_committed(root, claims, src, dst):
    """Every number in README.md and FINDINGS.md comes from results/claims.json."""
    template = (root / src).read_text()
    assert findings.render_text(template, claims) == (root / dst).read_text()


def test_findings_keep_their_caveats(root):
    assert findings.check_caveats((root / "docs" / "FINDINGS.template.md").read_text()) == []


@pytest.mark.parametrize("name", ["FINDINGS.md", "README.md"])
def test_no_overclaiming(root, name):
    assert findings.check_overclaims((root / name).read_text()) == []
