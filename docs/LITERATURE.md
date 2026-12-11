# Related work

This page places the result, it does not review the field. The sources below were found by a
web search in December 2026 and are listed by title and docket; none of them
was reviewed in depth for this project.

## What is already well known

- That **wind dominates overhead-line ampacity** and that the static 0.61 m/s perpendicular-wind
  assumption is the weak point of a static rating is a standard result in the dynamic line rating
  (DLR) literature, including work by Idaho National Laboratory on conductor temperature
  sensitivity and on variable ratings, and by EPRI.
- That **ambient-adjusted ratings** (AARs) are now required for US transmission: FERC Order 881,
  *Managing Transmission Line Ratings*, Docket RM20-16. FERC's later advance notice of proposed
  rulemaking on dynamic line ratings is Docket RM24-6. Regional transmission organisations,
  including PJM, have published their AAR implementations.
- That **an ambient-adjusted rating can overstate capability on calm nights** has been measured
  in the field: Engel, Marmillo, Amini, Elyas and Enayati, "An Empirical Analysis of the
  Operational Efficiencies and Risks Associated with Line Rating Methodologies", CIGRE-US National
  Committee 2021 Next Generation Network Paper Competition. On a 115 kV line in Massachusetts with
  477 kcmil ACSR (Pelican), monitored from April 2020 to March 2021, the measured dynamic rating
  fell below the AAR 22% of the time in summer and 27% in winter, most often at night when wind
  speeds are lower.
- That **transformer nameplates leave margin on peaky loads** follows directly from IEEE C57.91
  and is the basis of utility emergency and cyclic loading guides.

## What this repository adds

- An **exact, per-hour attribution** of the static and ambient-adjusted rating errors to
  ambient, wind speed, wind angle and solar, showing that the static rating's ambient assumption
  absorbs a wind error rather than describing ambient risk.
- The **interaction, attributed**: adjusting a static rating for ambient alone, while keeping its
  wind assumption, removes the cover and leaves the rating too high mainly on calm nights. Engel
  et al. (2021) measured that exposure on one line; this repository splits it hour by hour across
  ambient, wind speed, wind angle and solar at three climates, and shows that the static rating's
  ambient assumption is what had been absorbing the wind error. In our search we did not find that
  attribution published. That is a statement about our search, not a claim that no one has shown it.
- A **falsification sweep** that reports where each claim fails, rather than a single best case.

If you know of other prior work on the ambient-adjusted rating's calm-night exposure, measured or
modelled, please open an issue so it can be cited here.
