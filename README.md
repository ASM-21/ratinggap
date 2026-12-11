# ratinggap

[![CI](https://github.com/ASM-21/ratinggap/actions/workflows/ci.yml/badge.svg)](https://github.com/ASM-21/ratinggap/actions/workflows/ci.yml)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)

**Rule tested:** A static thermal rating is a safe, conservative number for an overhead line or a distribution transformer. **Verdict: Narrower than claimed.**

**How wrong are static thermal ratings of grid hardware, in which direction, and which assumption carries the error?**

> **Independent personal project.** This is independent personal work, done on my own time. It is separate from my employer, and nothing from that job is connected to it or used in it. It uses only public data: the typical-meteorological-year weather files distributed with pvlib, and parameters published in IEEE Std 738 and IEEE Std C57.91. It describes no utility's actual ratings practice.

The short version: Static line ratings are low in almost every hour, but they stay safe mainly because the design ambient is the hottest hour of the year, which covers for a wind assumption that fails on calm nights. Ambient-adjusted ratings remove that cover and keep the wind assumption: they rate a conductor above what it can carry in 5% to 15% of hours. Transformer nameplates err the other way, and the hottest day, not insulation aging, sets their real limit. For new EV and heat pump load, a two-design-day transformer check holds for heat pumps but overstates how many EV homes fit by a median of 3 in ten.

## Results

One 795 kcmil ACSR (Drake) conductor at a 75 C limit, four line orientations, one typical year per station.

| | Greensboro, NC | Miami, FL | Sand Point, AK |
|---|---|---|---|
| Median capability / static rating | 1.85x | 1.79x | 1.79x |
| Hours static rating is too high | 1.0% | 0.3% | 2.5% |
| Hours ambient-adjusted rating is too high | 14.7% | 5.2% | 10.2% |
| Share of those hours at night | 75% | 87% | 70% |
| Median extra sag in those hours (300 m span) | 0.83 m | 0.40 m | 0.91 m |
| Hours too high, still-air ambient-adjusted rating | 0.2% | 0.1% | 0.1% |
| Transformer peak for normal aging (x nameplate) | 1.61x | 1.43x | 1.73x |
| Transformer peak at a 120 C hot spot (x nameplate) | 1.16x | 1.16x | 1.47x |

![Capability over rating, by method](docs/figures/ratio_by_method.png)

The static rating's shortfall is carried almost entirely by wind speed and wind angle; ambient temperature only ever pushes the static rating in the safe direction:

![Which assumption carries the shortfall](docs/figures/shortfall_attribution.png)

The ambient-adjusted rating fails at night and in calm air:

![When the ambient-adjusted rating is too high](docs/figures/aar_when.png)

The full argument, the scope conditions and everything that was tried to break it are in [FINDINGS.md](FINDINGS.md). The method is in [docs/METHODS.md](docs/METHODS.md).

## Track 9: EV and heat pump load on a service transformer

New electrified load is where the transformer limit matters most, and [saturationpoint](https://github.com/ASM-21/saturationpoint) checks it with two design days. Track 9 runs the same C57.91 limit over every day of the typical year instead. One synthetic transformer serves 10 gas-heated homes and is sized so their existing peak is 80% of nameplate; homes adopt in random order, median over 30 draws.

| Share of the 10 homes that fit | Greensboro, NC | Miami, FL | Sand Point, AK |
|---|---|---|---|
| EV, nameplate | 0% | 0% | 0% |
| EV, C57.91 over the full year | 30% | 10% | 30% |
| EV, C57.91 on two design days | 50% | 50% | 60% |
| EV, design days with stacked charging | 10% | 10% | 20% |
| Heat pump, C57.91 over the full year | 50% | 90% | 50% |
| Heat pump, C57.91 on two design days | 50% | 90% | 50% |
| Aging with an EV in every home, midnight timer vs unmanaged (x normal) | 23 vs 0.6 | 302 vs 7.7 | 530 vs 5.3 |

Heat pump load follows the weather, so the coldest day is a fair stand-in. EV load binds on whichever day the charging sessions happen to stack, which the weather does not pick, so the design days overstate. Giving the design day stacked charging (every car arriving at the mean time with a 90th percentile session) closes most of the gap. Details and the falsification are in [FINDINGS.md](FINDINGS.md#track-9-new-ev-and-heat-pump-load-on-a-service-transformer).

![Homes that fit on one transformer, by limit](docs/figures/electrification_fit.png)

## Why the numbers can be trusted

- **The physics reproduces the standard.** The IEEE 738-2006 worked example gives 1025 A here against the published 1025 A, and the test suite pins solar, convective and radiated heat to within 1%.
- **Every number in this README and in FINDINGS.md is rendered from `results/claims.json`.** CI reruns the full analysis and fails if either document no longer matches what the code produces.
- **The attribution is exact.** Each hour's error is split over four inputs with a full Shapley decomposition (16 rating evaluations per hour), and a test checks that the shares sum to the total.
- **Uncertainty respects weather.** Confidence intervals resample whole days, not independent hours.
- **The claims were attacked.** Track 8 reruns the three line claims under 17 changed analyst choices and the transformer claims under 7. One line claim failed in 6 of 54 cases, and the verdict was narrowed to match. Track 9's five claims were rerun under 13 changes; two failed in 2 cases each, and FINDINGS.md says where.
- **The prose is guarded.** A test fails if FINDINGS.md loses one of its scope caveats or uses an overclaiming word from a fixed list outside a quotation.

## Run it

```bash
pip install -e ".[test,figures]"
python -m ratinggap.pipeline --figures   # about five minutes; rewrites results/, figures, FINDINGS.md, README.md
pytest
```

The weather comes from files that ship inside pvlib, so nothing is downloaded. `ratinggap.weather.load_isd_csv` reads a NOAA ISD hourly file if you want to try a station of your own.

## Layout

| Path | What it holds |
|---|---|
| `src/ratinggap/heat_balance.py` | IEEE 738 steady-state heat balance (Track 1) |
| `src/ratinggap/weather.py` | Typical-year weather loaders and solar geometry (Track 2) |
| `src/ratinggap/ratings.py` | Static, seasonal, ambient-adjusted and actual ratings (Track 3) |
| `src/ratinggap/attribution.py` | Exact Shapley attribution of each hour's rating error (Track 4) |
| `src/ratinggap/transient.py` | Conductor thermal inertia over a full year (Track 5) |
| `src/ratinggap/sag.py` | Bilinear ACSR sag and tension (Track 6) |
| `src/ratinggap/transformer.py` | IEEE C57.91 Clause 7 hot spot and insulation aging (Track 7) |
| `src/ratinggap/falsify.py` | Scenario sweep that tries to break each claim (Track 8) |
| `src/ratinggap/electrification.py` | EV and heat pump load on a service transformer, full year vs design days, and its falsification (Track 9) |
| `src/ratinggap/pipeline.py` | Runs everything and writes `results/` |

## Citing and versions

See [CITATION.cff](CITATION.cff). Changes by version are in [CHANGELOG.md](CHANGELOG.md), and what could make the result stronger is in [ROADMAP.md](ROADMAP.md). Apache-2.0 licensed; third-party notices are in [NOTICE](NOTICE).

---

Part of **Rules of thumb, tested**: each repo takes a rule people repeat, checks it on public data, and gives one verdict: Holds, Fails, or Narrower than claimed. The others are on [github.com/ASM-21](https://github.com/ASM-21).
