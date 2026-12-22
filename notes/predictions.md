# Predictions stated before the run

Each entry is committed, and pushed to GitHub, before the script that tests it exists. The
result is reported against the entry as written, whichever way it comes out. Entries are never
edited after their run; a correction goes in a new entry.

## Session 7: buildings sharing one transformer (stated 13 Dec 2026, before any group was computed)

Setup. Groups of k measured buildings from one Building Data Genome 2 site and year share one
transformer; k = 1, 2, 4, 8, 16, 32, random groups. Each building's load is scaled to its own
annual peak before summing, so every building counts equally, as similar-sized customers would.

Terms. CF is the coincidence factor: the group's peak over the sum of the buildings' peaks.
p*_G is the peak (x nameplate) at which the shared transformer ages at the normal rate, and H is
the harmonic mean of the buildings' own p*. The nameplate a shared transformer needs, over the
sum of the nameplates separate transformers need, is exactly CF x H / p*_G. Sizing a shared
transformer by applying the coincidence factor to separately sized nameplates assumes
H / p*_G = 1.

1. Sharing saves less than the coincidence factor says. Summing loads flattens them, and a
   flatter load can run less far above nameplate, so p*_G falls below H. Predicted: median
   H / p*_G above 1 at every k from 2 up, rising with k and levelling off; at k = 8, coincidence
   sizing undersizes the shared transformer by 2% to 10% (median).
2. Falsified if the median H / p*_G at k = 8 is below 1.02: the bias would then be too small to
   matter next to the 10% screen tolerance used elsewhere in this repo.
3. The session 6 screen (fitted on single buildings, never on groups) ranks group p*_G at
   Spearman 0.7 or better, with a median ratio of screen to actual between 0.9 and 1.1.

### Result (run 13 Dec 2026; results/building_groups.json, `prediction_scoring`)

All three held as written. Median H / p*_G was above 1 at every k (1.018, 1.052, 1.078, 1.098,
1.119 for k = 2 to 32) and rose with k. It slowed (3.4 points from 2 to 4 buildings, 2.1 from 16
to 32) but did not level off within 32 buildings, so "levelling off" overstated it; the trend is
the same on a fixed set of 10 site-years. At k = 8, coincidence sizing undersized the shared
transformer by a median 7.2% (95% site-bootstrap interval 4.8% to 9.5%), inside the predicted
2% to 10%. Item 2 did not trigger: H / p*_G at k = 8 was 1.078. The session 6 screen ranked
groups at Spearman 0.93 with a median ratio of 1.05.

## Session 8: which limit binds, aging or temperature (stated 13 Dec 2026, before any limit was computed)

Setup. Sessions 5 to 7 size every transformer by insulation aging alone: p_star, the annual peak
at which a year's aging equals normal life. Session 8 adds temperature limits, marched with the
same Clause 7 model over the same years: the year's highest top-oil and hot-spot temperatures.
Limits tested: (a) top oil 120 deg C and hot spot 200 deg C, the residential distribution
transformer limits restated from C57.91-2011 by Dong, Nassif and Li (2019); (b) hot spot
140 deg C, the long-time emergency level; (c) hot spot 120 deg C, a stricter cap. The binding
tolerable peak is the lowest of the aging peak and the limit peaks.

1. Temperature, not aging, usually binds on measured buildings. Under (a), a temperature limit
   (most often top oil) binds before normal aging in more than half of the 1,418 building-years,
   and the median binding peak is 1.35 to 1.60 times nameplate, against 1.66 for aging alone.
   Under (b), temperature binds in more than 90%. Falsified if (a) binds in fewer than half.
2. Load shape still dominates. Under (a), air temperature's share of the explained variance in
   the binding peak rises above the 9% found for aging alone but stays under 50%, so the
   transformer half of the cross-track hypothesis still holds on measured loads.
3. Sharing still costs headroom. Under (a), applying the coincidence factor to separately sized
   nameplates still undersizes a transformer shared by eight buildings, by a median 2% to 10%.

No prediction is made for the 18 simulated home groups; they are reported as found.

### Result (run 13 Dec 2026; results/limits.json, `prediction_scoring`)

Item 1 failed as written, on its own falsification line. Under (a), temperature binds before
aging in 44% of building-years, not more than half (top oil 37%, hot spot 7%), and the median
binding peak is 1.61 times nameplate, just above the predicted 1.35 to 1.60; aging alone gave
1.66. Where temperature does bind under (a), it lowers the peak by a median 4% (5th percentile
11%). The part about (b) held: the 140 deg C hot spot binds in 97%, with a median of 1.42. Under
(c), 120 deg C binds in all building-years, median 1.25, and 39% fall below 1.2.
Item 2 held: air temperature's share of the explained variance is 14% under (a), 26% under (b)
and 32% under (c), all above aging's 9% and below half.
Item 3 held: under (a), coincidence sizing undersizes eight shared buildings by a median 6.0%
(3.9% under (b), 4.3% under (c)).
Found after scoring, not predicted: temperature binds where aging is most lenient. Under (a) it
binds in 68% of the lowest-load-factor third of building-years and 14% of the highest, and in 16
of the 18 simulated home groups, whose load factors are lower still.

## Session 9: what an overheated hour does to clearance (stated 22 Dec 2026, before any sag was computed)

Setup. The overheated line-hours of session 3 (conductor above its 75 deg C limit under static
and AAR operation, both wind brackets, peaks at 1.0 and 1.2 times the static rating) are turned
into sag. Model: a level 300 m Drake span, parabolic geometry, aluminium and steel strained
together with their own moduli (55 and 190 GPa) and expansion coefficients (23.0 and 11.5 per
million per deg C), aluminium unable to carry compression (so above the knee the steel carries
the load), 20% of rated strength at 15 deg C. Creep enters as a permanent aluminium strain equal
to its thermal strain over an equivalent temperature; 15 deg C is the utility practice Guo et
al. (2021) report. Extra sag is sag at the hour's temperature less sag at 75 deg C, the design
point, in the same creep state. Worst clean hour: AAR, peak 1.2, pessimistic bracket, 100.6 deg C.

1. The worst clean hour, with no creep, sags 0.5 to 1.2 m below the 75 deg C design sag.
2. With no creep the knee lies above every temperature these hours reach, so ignoring it moves
   the worst-hour extra sag by under 1%. Creep equal to 15 deg C lowers the knee by 20 to 40 deg C.
3. The session 3 severity measure, degree-hours above 75 deg C, ranks the cases the same as
   metre-hours of extra sag: Spearman 0.95 or better. Falsified below 0.90.
4. At the worst hour, the over-temperature adds 1.5 to 3 times as much sag as 15 deg C of creep
   adds at 75 deg C.

### Result (run 22 Dec 2026; results/sag.json, `prediction_scoring`)

All four held as written. The worst clean hour (Orlando typical year, AAR, peak 1.2,
pessimistic bracket, 100.6 deg C) sags 0.81 m below the 75 deg C design sag of 8.51 m; one
assumption at a time moves that from 0.65 m (200 m span) to 0.93 m (400 m span). With no creep
the knee is at 135.8 deg C and ignoring it changes nothing at the worst hour; 15 deg C of creep
moves the knee to 110.5 deg C (down 25.3) and adds 0.38 m at 75 deg C, so the worst hour's
over-temperature adds 2.15 times as much. Degree-hours rank the 34 cases with any overheating
exactly as metre-hours of extra sag do (Spearman 1.00), which makes item 3 close to certain in
hindsight: below the knee, sag rises almost linearly with temperature. Not predicted: at 25 deg C
of creep the knee (93.9 deg C) falls below the worst hour, and ignoring it would then overstate
that hour's extra sag by 14%.
