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
