# Contributing

## Setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[test,figures]"
pytest -q
python -m ratinggap.pipeline --figures
```

No network access is needed. The weather files ship inside pvlib.

## Conventions

- **Numbers come from code, never from prose.** README.md and FINDINGS.md are rendered from
  `docs/*.template.md` and `results/claims.json`. Edit the template, rerun the pipeline, commit
  the results and the rendered documents together. CI fails if they disagree.
- **Physics changes need a reference case.** A change to `heat_balance.py`, `transient.py`,
  `sag.py` or `transformer.py` keeps its published or analytic test target green, or adds one.
- **A claim that cannot be evaluated is untested, not passed.** Track 8 reports undefined cases
  separately. Do not add a threshold or fallback that turns "undefined" into "holds".
- **Time labels are checked against the sun.** A data loader must pass the beam-light-at-night
  test in `tests/test_weather.py`; it caught a one-hour shift in the TMY2 file.
- **Scope caveats are load-bearing.** `findings.REQUIRED_CAVEATS` lists sentences FINDINGS.md
  must keep. Removing one is a change to the claim and needs a reason in the commit message.

## Adding a falsification scenario

Add one entry to `SCENARIOS` (lines) or `TRANSFORMER_SCENARIOS` in `falsify.py`. Change one
analyst choice per scenario, rerun the pipeline, and update FINDINGS.md if a claim's status moves.
