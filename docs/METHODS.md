# Methods

Eight tracks, each a module in `src/ratinggap/`. Every number reported comes out of
`python -m ratinggap.pipeline`; nothing is typed in by hand.

## Track 1. Heat balance (IEEE Std 738-2006)

Steady state: `I^2 R(Tc) + q_s = q_c + q_r`.

- **Convection.** The larger of the two forced-convection forms (low and high Reynolds number)
  and natural convection, with air density, viscosity and conductivity at the film temperature
  and the wind direction factor `K_angle = 1.194 - cos(phi) + 0.194 cos(2 phi) + 0.368 sin(2 phi)`.
- **Radiation.** `q_r = 17.8 D eps [((Tc+273)/100)^4 - ((Ta+273)/100)^4]`.
- **Solar.** For the rating assumptions, the standard's clear-sky polynomial at the given sun
  altitude. For the actual capability, measured light on a cylinder: beam `DNI sin(theta)`
  where `theta` is the angle between the sun and the conductor axis, plus diffuse `DHI pi/2`,
  plus optional ground-reflected `albedo GHI pi/2`, all times `D` and absorptivity.
- **Resistance.** Linear between the published 25 C and 75 C AC values, extrapolated outside.
- **Inverse.** Conductor temperature for a given current is solved by bisection on
  `[Ta, 500 C]`; a test checks that it inverts the ampacity function.

Drake (795 kcmil 26/7 ACSR) uses the IEEE 738 example values. Linnet and Falcon use
approximate catalogue values and appear only in the Track 8 sensitivity runs.

## Track 2. Weather

Three typical-meteorological-year files that ship with pvlib 0.16:

| Station | File | Why it is here |
|---|---|---|
| Greensboro, NC | TMY3 `723170TYA.CSV` | humid subtropical, inland, many calm nights |
| Miami, FL | TMY2 `12839.tm2` | tropical, coastal, steady sea breeze |
| Sand Point, AK | TMY3 `703165TY.csv` | subarctic maritime, windy, cool |

Each row is one hour. TMY3 rows are labelled at the end of the hour; pvlib labels TMY2 rows at the
start, so TMY2 is shifted one hour to match. Sun position is computed with pvlib at the middle of
each hour. A typical year is twelve real months from different years; the source year of each
month and the file's measured-or-modelled flags are kept, because the analysis depends on how
light wind was reported.

## Track 3. Ratings

Four ratings for the same span, every hour, for line azimuths 0, 45, 90 and 135 degrees:

| Method | Ambient | Wind | Sun |
|---|---|---|---|
| Static | hottest typical-year hour, rounded up | 0.61 m/s, perpendicular | clear-sky solstice noon |
| Seasonal | hottest hour of May-Oct or Nov-Apr | same | same |
| Ambient-adjusted (AAR) | the hour's air temperature | same | static value by day, none at night |
| Actual | the hour's air temperature | the hour's measured speed and angle to the line | measured beam and diffuse |

A rating is *non-conservative* in an hour when it exceeds the actual capability. Ninety-five
percent intervals come from a day-block bootstrap (1,000 resamples of whole days), because hours
within a day share weather.

## Track 4. Attribution

For each hour, `ln(actual / rating)` is split over four inputs (ambient, wind speed, wind angle,
solar) with an exact Shapley decomposition: every subset of inputs is switched from the rating's
value to the hour's value (16 ampacity evaluations), and each input gets its weighted average
marginal effect. The shares sum exactly to the total. Two summaries are reported: share of all
variation (mean absolute share of each input, normalised) and share of shortfall (in the hours
where the rating was too high, each input's negative contributions as a fraction of all negative
contributions).

## Track 5. Transient

`m Cp dTc/dt = I^2 R(Tc) + q_s - q_c - q_r`, with `m Cp = 1310 J/(m C)` for Drake, integrated
explicitly at 120 s steps through the whole year at the AAR current. Weather and current are
interpolated linearly within each hour. Reported: hours more than 5 C over the limit at the top
of the hour and at any time within it, against the steady-state count. Time constants come from
a step change in current.

## Track 6. Sag

A level 300 m Drake span, parabolic, with a bilinear stress-strain model: aluminium and steel
share load in tension, aluminium carries no compression, so above the knee point the steel
alone carries the span. Everyday tension is 20% of rated breaking strength at 15 C. Aluminium
creep is represented by a permanent strain offset (0, 300 and 600 microstrain) that lowers the
knee point. Reported: extra sag relative to the 75 C design sag in the hours where the AAR
current drives the conductor past its limit.

## Track 7. Transformers (IEEE Std C57.91-2011, Clause 7)

Top-oil and winding hot-spot rises follow first-order responses to their ultimate values,
`dTO_u = dTO_R [(K^2 R + 1)/(R + 1)]^n` and `dH_u = dH_R K^(2m)`, with `dTO_R = 55 C`,
`dH_R = 25 C`, `R = 4`, `n = m = 0.8`, `tau_TO = 3 h`, `tau_w = 0.08 h`, computed exactly as
recursive filters at 5-minute steps. Aging acceleration is
`F_AA = exp(15000/383 - 15000/(theta_H + 273))`.

The load is synthetic: a two-peak residential daily shape scaled up on hot days (cooling) and
cold days (heating) from each station's own hourly temperature, normalised so the year's peak
hour is 1.0 per unit. Reported: the peak that gives normal aging over the year (annual mean
`F_AA = 1`), the peaks that first reach a 110, 120 and 140 C hot spot, and a two-input Shapley
split of the aging margin between load shape and ambient.

## Track 8. Falsification

Line claims, each tested at every station under every scenario:

- **L1.** The static rating is non-conservative in at most 3% of hours.
- **L2.** The AAR is non-conservative more often than the static rating.
- **L3.** Wind speed plus wind angle carry at least 90% of the static rating's shortfall.

Scenarios change one analyst choice at a time: every hour reported below 0.5, 1.0 or 1.5 m/s
raised to that speed (calm hours get a random direction, fixed seed); wind scaled by 0.7 and 1.3 (sheltering and exposure); wind angle forced
perpendicular or floored at 45 degrees; a 100 C or 50 C limit; a 40 C national design ambient;
a design ambient 5 C below the station maximum; a 1.0 m/s static wind; ground albedo 0.2; the
Linnet and Falcon conductors; measured-wind hours only; and source months before 2000 only.

Transformer claims (T1: nameplate peak is below the 120 C hot-spot peak; T2: the 140 C hot-spot
peak is below the equal-aging peak) are tested under changed time constants, loss ratio,
exponents and load shapes.

A claim is reported as *untested*, not as passing, when the attribution is undefined (for example,
when an intermediate assumption set leaves no thermal headroom and the log ratio is infinite).

## Track 9. New EV and heat pump load on a service transformer

One service transformer serves `N = 10` homes. Their base load is Track 7's weather-driven shape
scaled to 10,500 kWh a year each (assumed, roughly the US residential average), at a 0.95 power
factor, and the transformer is sized so the base annual peak is 0.8 of nameplate. Homes adopt new
load one at a time in a random order; each of 30 draws redraws the order, the EV sessions and the
heat pump homes, and results are medians over draws.

- **EV.** One 7.2 kW Level 2 charger per EV home. A home session on 85% of days, arrival
  `N(18.5 h, 1.75 h)` clipped to 14:00 to 23:45, energy lognormal (sigma 0.6) with a mean need of
  9 kWh a day, raised by 2% per C of daily mean below 10 C for range loss and cabin heat. Unmanaged
  charging starts on arrival; the timer starts everyone at midnight; staggered starts assign each
  home one of midnight, 01:00, 02:00 or 03:00. The same sessions feed all three strategies.
- **Heat pump.** Heat demand `UA (T_balance - T)` per home, `UA` lognormal around 0.30 kW/K
  (sigma 0.3), balance 15.5 C plus or minus 1.5 C. An air-source heat pump with the Staffell et al.
  (2012) COP regression `6.08 - 0.09 dT + 0.0005 dT^2`, `dT = 40 C - T` (floored at 15 K), sized
  to the station's 1% coldest hour and losing or gaining 2% of capacity per C away from it, with
  resistance backup for any shortfall. Cooling is unchanged, because the home already had central air.
- **Limits.** Nameplate (hourly load at most 1.0 per unit). C57.91 normal life over the full year:
  the 5-minute hot spot never above 120 C and no day's equivalent aging `F_EQA` above 1, which is
  saturationpoint's track R.2 criterion applied to all 365 days. The same criterion on the two
  design days only (lowest and highest daily mean temperature, each day's load and air repeated four
  times to a daily steady state). The design-day check with stacked charging (every EV arrives at
  18:30 with the 90th percentile session energy for that day). Annual normal aging (year's mean
  `F_AA` at most 1) and a 140 C hot spot are reported too.
- **Homes that fit** is the number of adopting homes before the first adoption level that breaks
  the limit. The binding day is the day with the smallest margin to either limit, in kelvin.

Falsification (claims E1 to E5 in FINDINGS.md) reruns the track with 10 draws under one change at a
time: transformer sized for 0.6 or 1.0 of base peak, 6 or 15 homes, 11.5 kW chargers, 6 or 13 kWh a
day, arrivals spread over 3 h, no cold-weather EV penalty, a heat pump sized to 0.8 of design load,
a 50 C supply temperature, a 5 h oil time constant and a loss ratio of 5.
