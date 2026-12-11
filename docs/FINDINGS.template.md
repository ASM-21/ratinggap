# ratinggap: findings

<!-- This file is rendered from docs/FINDINGS.template.md by `python -m ratinggap.pipeline`.
     Every number below is a placeholder filled from results/claims.json. Edit the template, not this file. -->

**Rule tested:** a static thermal rating is a safe, conservative number for a line or a transformer.
**Verdict: Narrower than claimed.** Static line ratings are conservative in most typical-year hours,
but mainly because their design ambient is hot enough to cover for a wind assumption that fails on calm
nights. An ambient-adjusted rating removes that cover and keeps the wind assumption, and it rates the
span above what the wire can carry in {{lines.stations.miami.methods.aar.frac_nonconservative|pct0}} to
{{lines.stations.greensboro.methods.aar.frac_nonconservative|pct0}} of hours. Transformer nameplates
point the other way: conservative on almost every day, with the hottest day, not insulation aging, setting the real limit.

Scope, stated once: three US stations, one typical meteorological year each, one 795 kcmil ACSR
conductor for the headline (two others in Track 8), IEEE 738 steady-state physics, and a synthetic
residential load for transformers. This is a model of the physics with measured weather. It is not a measurement of any real line
or transformer. It is an independent personal project that uses only
public data and published standard methods.

## The argument, in seven steps

**1. The heat-balance engine reproduces the standard.** On the IEEE 738-2006 worked example
(Drake, 100 C conductor, 40 C air, 0.61 m/s crosswind, latitude 30 N, 11:00 on June 10) this code gives
{{track1.ampacity_a|f0}} A against the published 1025 A, with solar gain {{track1.q_s|f2}} W/m
(published 22.45), radiated loss {{track1.q_r|f2}} W/m (39.1) and convective loss {{track1.q_c|f2}} W/m
(81.93). Tests pin all four.

**2. Static line ratings are low almost every hour.** With the design ambient set to each station's
hottest typical-year hour, 0.61 m/s perpendicular wind, full sun and a 75 C limit, the conductor could
carry a median {{lines.stations.greensboro.methods.static.median_headroom_ratio|x2}} (Greensboro),
{{lines.stations.miami.methods.static.median_headroom_ratio|x2}} (Miami) and
{{lines.stations.sandpoint.methods.static.median_headroom_ratio|x2}} (Sand Point) of its static rating.

**3. They are still too high in a minority of hours, and those hours are calm.** The static rating
exceeds the actual capability in {{lines.stations.miami.methods.static.frac_nonconservative|pct1}}
(Miami, 95% CI {{lines.stations.miami.methods.static.ci95_frac_nonconservative.0|pct1}} to
{{lines.stations.miami.methods.static.ci95_frac_nonconservative.1|pct1}}),
{{lines.stations.greensboro.methods.static.frac_nonconservative|pct1}} (Greensboro,
{{lines.stations.greensboro.methods.static.ci95_frac_nonconservative.0|pct1}} to
{{lines.stations.greensboro.methods.static.ci95_frac_nonconservative.1|pct1}}) and
{{lines.stations.sandpoint.methods.static.frac_nonconservative|pct1}} (Sand Point,
{{lines.stations.sandpoint.methods.static.ci95_frac_nonconservative.0|pct1}} to
{{lines.stations.sandpoint.methods.static.ci95_frac_nonconservative.1|pct1}}) of line-hours. Confidence
intervals resample whole days, because hours within a day share weather. In the worst such hour the
conductor could carry {{lines.stations.greensboro.methods.static.worst_shortfall|pct0}} less than its rating (Greensboro).

**4. Wind carries that error; ambient carries none of it.** An exact Shapley split of each hour's log
error over the four inputs gives wind speed plus wind angle
{{falsify_lines.scenarios.baseline.greensboro.wind_share_of_static_shortfall|pct0}},
{{falsify_lines.scenarios.baseline.miami.wind_share_of_static_shortfall|pct0}} and
{{falsify_lines.scenarios.baseline.sandpoint.wind_share_of_static_shortfall|pct0}} of the shortfall at the
three stations. The perpendicular-wind assumption alone is optimistic on average: real wind meets the
conductor at a lower angle, which costs a mean
{{lines.stations.greensboro.attribution_static.mean_log_gain.wind_angle|f2}} in log rating at Greensboro, roughly a tenth of the rating.
Ambient is the input that pays for it: across all hours it is the second-largest source of variation
({{lines.stations.greensboro.attribution_static.share_of_variation.ambient|pct0}} at Greensboro), and it
always moves in the safe direction, because the design ambient is the hottest hour of the year.

**5. Adjusting for ambient alone removes the cover and keeps the bad assumption.** An ambient-adjusted
rating (AAR) of the kind FERC Order 881 requires, with the hour's air temperature, sun by day and none
at night, and the static wind assumption kept, is above the actual capability in
{{lines.stations.greensboro.methods.aar.frac_nonconservative|pct1}} of hours at Greensboro (95% CI
{{lines.stations.greensboro.methods.aar.ci95_frac_nonconservative.0|pct1}} to
{{lines.stations.greensboro.methods.aar.ci95_frac_nonconservative.1|pct1}}),
{{lines.stations.miami.methods.aar.frac_nonconservative|pct1}} at Miami and
{{lines.stations.sandpoint.methods.aar.frac_nonconservative|pct1}} at Sand Point. Those hours are mostly
at night ({{lines.stations.greensboro.aar_bad_profile.night_frac|pct0}} at Greensboro) and mostly
reported calm ({{lines.stations.greensboro.aar_bad_profile.calm_frac|pct0}}). At the AAR current the
conductor reaches a median {{lines.stations.greensboro.aar_overtemp.median_tc_when_over|f0}} C in those
hours (95th percentile {{lines.stations.greensboro.aar_overtemp.p95_tc_when_over|f0}} C) against a 75 C limit.

**6. In clearance terms that is close to a metre.** With a bilinear ACSR sag model (aluminium goes
slack above the knee point), a 300 m Drake span designed for {{lines.design_sag_m|m1}} of sag at 75 C
sags a further {{lines.stations.greensboro.aar_overtemp.median_extra_sag_m|m2}} in the median
over-temperature hour at Greensboro and up to {{lines.stations.greensboro.aar_overtemp.max_extra_sag_m|m2}}.
Thermal inertia does not rescue it: the conductor's time constant is about
{{lines.transient.time_constant_s_static_wind|min}} in a 0.61 m/s wind and
{{lines.transient.time_constant_s_calm|min}} in still air, short against an hour. Integrating the full
year at the AAR current, {{lines.transient.frac_hours_over_mot_plus5_transient_at_hour_mark|pct1}} of
line-hours are more than 5 C over the limit at the top of the hour and
{{lines.transient.frac_hours_over_mot_plus5_transient|pct1}} pass that point at some time within the hour,
against {{lines.transient.frac_hours_over_mot_plus5_steady|pct1}} in the steady-state analysis.

**7. Transformer nameplates err the other way, and the hottest day binds before aging does.** With a
synthetic residential load whose annual peak equals nameplate, insulation ages at
{{transformers.stations.greensboro.nameplate_peak_annual_faa|pct1}} of the normal rate at Greensboro
and the hot spot never passes {{transformers.stations.greensboro.nameplate_peak_max_hotspot|f0}} C.
Loading for normal aging would allow a peak of
{{transformers.stations.greensboro.equal_aging_peak|x2}} nameplate, and the load shape, not the ambient,
carries {{transformers.stations.greensboro.share_load_shape|pct0}} of that margin
({{transformers.stations.miami.share_load_shape|pct0}} at Miami,
{{transformers.stations.sandpoint.share_load_shape|pct0}} at Sand Point). But on the hottest typical day a
120 C hot-spot limit is reached at {{transformers.stations.greensboro.hotspot_120_peak|x2}} and a 140 C
limit at {{transformers.stations.greensboro.hotspot_140_peak|x2}}. Sizing a peak by the aging
arithmetic alone would overstate what the hottest day allows.

## What would fix the line result

The AAR's error comes from pairing hourly ambient with a fixed 0.61 m/s wind. Re-running the AAR with a
still-air assumption (natural convection only) brings the non-conservative share to
{{lines.stations.greensboro.aar_wind_sweep.0.00.frac_nonconservative|pct1}} at Greensboro,
{{lines.stations.miami.aar_wind_sweep.0.00.frac_nonconservative|pct1}} at Miami and
{{lines.stations.sandpoint.aar_wind_sweep.0.00.frac_nonconservative|pct1}} at Sand Point, at or below the
static rating's. What it keeps of the gain differs by climate: a median
{{lines.stations.greensboro.aar_wind_sweep.0.00.median_gain_over_static|x2}} the static rating at
inland Greensboro, {{lines.stations.miami.aar_wind_sweep.0.00.median_gain_over_static|x2}} at Miami and
{{lines.stations.sandpoint.aar_wind_sweep.0.00.median_gain_over_static|x2}} at Sand Point. Anything
between still air and 0.61 m/s trades the two off (results/results.json, `aar_wind_sweep`). Getting
both the gain and the safety needs measured wind, which is a dynamic rating, not an ambient one.

## Track 8: what we tried to break, and what broke

Three claims were rerun under {{falsify_lines.verdict.n_scenarios|int}} single changes to the analyst
choices, at every station (table in results/results.json, `falsify_lines`):

- **L2, "the AAR is too high more often than the static rating", held in every scenario at every
  station**, including calm reports filled in as 0.5, 1.0 and 1.5 m/s, sheltered and exposed spans,
  a 100 C limit, other conductor sizes, measured-wind hours only and pre-2000 source months only.
  With calm filled in at 1.5 m/s (the 3-knot calm threshold of airport sensors) the AAR is still too
  high in {{falsify_lines.scenarios.calm reported as 1.5 m/s (3 knots).greensboro.aar_nonconservative|pct1}}
  of Greensboro hours, against {{falsify_lines.scenarios.calm reported as 1.5 m/s (3 knots).greensboro.static_nonconservative|pct1}}
  for the static rating.
- **L1, "static ratings are conservative in at least 97% of hours", failed** in {{falsify_lines.verdict.L1.n_failures|int}} of {{falsify_lines.verdict.n_cases|int}}
  station-scenarios, all where the design margin is thinner. Five are at Sand Point, the windiest and
  coolest station (a 100 C limit, a design ambient 5 C below the station maximum, a 1.0 m/s static
  wind, the smaller Linnet conductor, and pre-2000 source months); the sixth is the 1.0 m/s static
  wind at Greensboro.
  The worst was {{falsify_lines.verdict.max_static_nonconservative|pct1}} of hours. So the
  static rating's safety is a property of how hot its ambient assumption is, not of the method.
- **L3, "wind carries at least 90% of the static shortfall", held wherever it could be tested.** At a
  50 C limit in Greensboro and Miami the split is undefined, because intermediate assumption sets leave
  no thermal headroom at all; those cases are reported as untested, not as passes.

Transformer claims ("nameplate is conservative at a 120 C hot-spot limit" and "the hot-spot limit binds
before aging") held across {{falsify_transformers.verdict.n_scenarios|int}} changes to time constants, loss ratio, exponents and load shape.

## What this does not show

- A typical meteorological year is twelve real months from different years. It under-represents
  extremes, and its calm-hour count depends on the instruments of each source year: Greensboro's
  September comes from 2003, and {{lines.stations.greensboro.september_calm_frac|pct0}} of its hours are
  reported calm, against {{lines.stations.greensboro.calm_frac|pct0}} for the whole typical year. The calm-fill and pre-2000 scenarios exist because of this.
- Station wind is not conductor wind. Airport anemometers sit at 10 m in open ground; spans run through
  terrain and trees. The x0.7 and x1.3 scenarios bracket that, but a real line needs its own sensors.
- Wind direction is resolved only to the reported 10 degrees, and line orientation is unknown, so four
  orientations are pooled with equal weight.
- The sag model ignores creep history and assumes a level span; the knee point it finds
  ({{lines.knee_point_c|f0}} C) moves with assumed aluminium slack, though the 75 to 100 C sag increase
  barely does ({{lines.sag_creep_sensitivity.0ue.extra_sag_75_to_100_m|m2}} to
  {{lines.sag_creep_sensitivity.600ue.extra_sag_75_to_100_m|m2}}).
- The transformer load is synthetic. It is shaped by each station's own temperatures, but no real
  feeder metering was used, and the parameters are typical values for a 65 C rise oil-natural unit.
- Nothing here describes any utility's actual ratings practice. The static assumption set is a common
  planning convention written out explicitly so it can be changed.
