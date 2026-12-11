# Changelog

## Unreleased

Documentation only; no code, results or claims changed.

- README opens with the rule and verdict on one line, matching the other Rules of thumb, tested
  repos, and the independence note now also says the repo describes no utility's ratings practice.
- Related work now cites Engel et al. (2021), a field measurement of ambient-adjusted rating
  overstatement at night on a 115 kV line, and narrows what this repository adds to the attribution.
- Added release notes for 0.2.0 (`docs/RELEASE_NOTES_v0.2.0.md`), project URLs in `pyproject.toml`,
  and EV and heat pump keywords in `pyproject.toml` and `CITATION.cff`.

## 0.2.0 (2026-12-11)

Track 9: new EV and heat pump load on a service transformer. Runs the IEEE C57.91 normal-life limit
over every day of the typical year and compares it with nameplate and with the two-design-day check
that saturationpoint's track R.2 uses. Verdict: the design days hold for heat pumps and overstate
EV room by a median of three homes in ten; a design day with stacked charging closes most of the
gap. Five claims and 13 falsification scenarios; E2 and E4 each fail in two cases, stated in
FINDINGS.md. Earlier results are unchanged.

## 0.1.0 (2026-12-11)

First release. Eight tracks: IEEE 738 heat balance, typical-year weather, four rating methods,
Shapley attribution, transient, ACSR sag, IEEE C57.91 transformer aging, and a falsification
sweep. Verdict: Narrower than claimed.

Fixed before release: pvlib labels TMY2 rows at the start of the hour while TMY3 rows carry the
end of the hour. The Miami file was read one hour early until a beam-light-at-night test caught
it. The Miami numbers moved by a few tenths of a percentage point; no conclusion changed.
