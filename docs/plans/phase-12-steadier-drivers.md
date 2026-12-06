# Phase 12: Steadier "What's driving it"

**Goal:** real links are reported on everyday-sized files, and weak ones are still hidden. Found with a
realistic HR file (810 employees, leaving planted to depend on overtime, satisfaction and years since
promotion): the section said "none strong enough". The gradient-boosting model overfits at this size, and
it was judged on one random 70/30 split: it scored AUC 0.614 against the 0.65 bar, while a plain logistic
regression on the same data scores 0.74 ± 0.04 in 5-fold cross-validation.

## Approach

1. **Judge on cross-validation, not one split:** 5 folds (stratified for yes/no outcomes); the score is
   the mean over the folds, so one unlucky split can't hide or invent a driver. The bars stay where they
   are (AUC 0.65, R² 0.10).
2. **Two candidate models, keep the better:** a regularised gradient boosting (shallow trees, larger
   leaves) for interactions and curves, and a linear model (logistic or ridge regression, with categories
   one-hot encoded, numbers scaled, blanks filled) that holds up on small files. Same folds for both.
3. **Importance on held-out data in every fold:** permutation importance for the chosen model on each
   fold's unseen part; a factor counts only when its mean importance is clearly above zero
   (mean − 2 standard errors over the folds). The rest is unchanged: ≥ 5% share, at most 5 drivers, each
   explained with group values computed by code and a significance check, private numbers only as bands
   of at least 10 rows.
4. **Time:** at most 20,000 rows go into the model (was 50,000), so five folds stay within a few seconds.

## Checks

The existing tests keep passing (SaaS: Contract is a driver, score ≥ 0.65; HR sample: Overtime and
Satisfaction, with their group values unchanged; retail: no drivers). New tests: a planted link in a small
file is found; pure noise is not. Before/after on the four samples and the two realistic files (score,
drivers, time); the realistic HR report in the app shows its drivers.

## Outcome (done)

- `insights/drivers.py` scores two candidates on the same 5 folds (stratified for yes/no outcomes): a
  regularised gradient boosting (depth 3, leaves of at least 20, L2 1.0) and a linear model (one-hot
  categories, scaled numbers with blanks filled, logistic or ridge regression). The better mean score is
  kept, against the same bars. Permutation importance is measured on each fold's unseen part; a factor
  counts when its mean is more than 2 standard errors above zero. The chosen model is recorded in the
  finding's evidence (`model`). At most 20,000 rows go into the model.
- Before → after (score, drivers, time):

  | File | Before | After |
  | --- | --- | --- |
  | Retail sample | none, 0.2 s | none (0.58), 3.1 s |
  | SaaS sample | AUC 0.787: NPS, Contract, Feature adoption, 0.6 s | AUC 0.833: NPS, Contract, Feature adoption, 2.6 s |
  | Marketing sample | none (no yes/no or average outcome) | same |
  | HR sample | AUC 0.695: Overtime, Avg weekly hours, Satisfaction, 0.6 s | AUC 0.784: Overtime, Satisfaction, 2.8 s |
  | Realistic HR file (810 rows) | none, 0.2 s | AUC 0.761 (linear): Works overtime 55%, Job satisfaction 17%, 1.9 s |
  | Realistic orders file | none (no outcome to model) | same |

  Average weekly hours dropped out of the HR sample's list: it moves with overtime, and the steadier
  check no longer counts both. Years since promotion, weakly planted in the realistic HR file, is not
  reported; the two strong plants are.
- In the app (fresh upload of the realistic HR file, real Claude): "What's driving it" shows Works
  overtime (Yes 27.7% vs No 5.3%) and Job satisfaction (1 to 3: 17.8% vs 4 to 5: 2.0%), and the headline
  names both.
- Cost: driver analysis takes about 2 to 3 seconds instead of under 1.
- Found on the way: a race in `api/analysis.py`. If the progress stream read the status between the result
  being saved and the run writing "done", it wrote a bare "done" itself, and the progress page lost its step
  details (an intermittent test failure). The status now waits for the run to finish marking it done.
- Checks: 2 new tests in `tests/test_drivers.py` (a planted link in a 600-row file is found; pure noise
  on three seeds is not) and 1 for the race; 262 backend tests (three full runs green), ruff, tsc,
  ESLint (0 warnings), build, Playwright 3/3.
