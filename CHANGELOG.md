# Changelog

## 0.1.0 (2026-12-11)

First release. Eight tracks: IEEE 738 heat balance, typical-year weather, four rating methods,
Shapley attribution, transient, ACSR sag, IEEE C57.91 transformer aging, and a falsification
sweep. Verdict: Narrower than claimed.

Fixed before release: pvlib labels TMY2 rows at the start of the hour while TMY3 rows carry the
end of the hour. The Miami file was read one hour early until a beam-light-at-night test caught
it. The Miami numbers moved by a few tenths of a percentage point; no conclusion changed.
