# ratinggap 0.2.0

Text for the GitHub release body when v0.2.0 is tagged. The tag and the release are not created yet.

---

**Rule tested:** A static thermal rating is a safe, conservative number for an overhead line or a distribution transformer. **Verdict: Narrower than claimed.**

## What's new in 0.2.0

Track 9 asks how much new EV and heat pump load one service transformer can take. It runs the IEEE C57.91 normal-life limit over every day of a typical year and compares it with nameplate and with the two-design-day check (coldest and hottest day) that [saturationpoint](https://github.com/ASM-21/saturationpoint) uses.

- **Nameplate admits no EV homes** at any of the three stations; the full-year thermal limit admits 10% to 30%.
- **For heat pumps the design days hold.** Heat pump load follows the weather, so the coldest day is a fair stand-in.
- **For EVs the design days overstate** how many homes fit by a median of 3 in 10, because the binding day is the day charging sessions stack, which the weather does not pick. A design day with stacked charging closes most of the gap.
- **A midnight charging timer** fits more cars at first, then ages the transformer 23 to 530 times the normal rate once every home has an EV, against 0.6 to 7.7 unmanaged. Staggering the start over four hours avoids it.
- Five claims were rerun under 13 changed assumptions. Two failed in 2 cases each, and FINDINGS.md says where.

Results from 0.1.0 (Tracks 1 to 8, overhead lines and transformer aging) are unchanged. See [CHANGELOG.md](../CHANGELOG.md) and [FINDINGS.md](../FINDINGS.md).

## Reproduce

```bash
pip install -e ".[test,figures]"
python -m ratinggap.pipeline --figures
pytest
```

Every number in the README and FINDINGS is rendered from `results/claims.json`, and CI fails if the documents stop matching what the code produces.

---

This is independent personal work, done on my own time. It is separate from my employer, and nothing from that job is connected to it or used in it. Public data and published standard methods only.

## Repository settings to apply when going public (not part of the release body)

- Description (already set): "Rules of thumb, tested: how wrong static thermal ratings of lines and transformers are, and which assumption carries the error."
- Topics (none set yet): `rules-of-thumb-tested`, `power-systems`, `thermal-rating`, `ampacity`, `ieee-738`, `transformer-aging`, `dynamic-line-rating`, `electric-vehicles`, `heat-pumps`, `reproducible-research`
