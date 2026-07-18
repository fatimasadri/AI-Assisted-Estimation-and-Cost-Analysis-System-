# Ramsis Man-Hour Estimation — V4 (Physical-Joint Model)

## What changed and why

V3 reported ~14% median error, but its top feature was `n_joint_activities` — the count of
labour records. Since `total_manhours` is the **sum of those same records**, the model was
learning arithmetic, not engineering. An estimator can't know future record counts, so that
model could never quote a real job. V4 rebuilds the data foundation.

### Confirmed with Ramsis before rebuilding
- Repeated `LS1` rows on the same part are **re-logs of ONE seam** (18/24 sample rows were exact
  duplicates: same welder, same day, same hours) — not separate joints.
- **`D<n>` / `C<n>` are the two welds of nozzle `N<n>`** — so `Sub Part ID` identifies the
  physical part. The joint schedule was already in the data.
- Dimension columns mean **different things per part type**: shell = ID/thickness/length,
  nozzle = NB/OD/length, base ring = ID/OD/thickness.
- Blank joint no = **indirect work whose hours were estimated by hand**, not measured.

### Fixes (each addresses a specific review point)
| Issue | Fix |
|---|---|
| Labour-record count leak | Physical joint = `Contract+Equip+Part+SubPart+JointNo`; re-logs summed |
| 52.7% "unknown" joints | Separated as INDIRECT; modelled as an add-on ratio, not a joint type |
| `thickness = 1450` | Part-type-aware dimension decoding (1450 = base-ring **outer diameter**) |
| Material/cladding destroyed | Preserved as categorical features |
| Weight ~33× inflated | Deduplicated at physical-part level before summing |
| Test set used for selection | Selection by **GroupKFold CV only**; test touched once |
| Random split leaks contracts | `GroupShuffleSplit` by `Contract No` — test = unseen contracts |
| Importance charted wrong model | Permutation importance on the **selected** model |
| Redundant count features | Removed; joint-level rows make them unnecessary |
| Single number implies precision | Prediction intervals from CV residuals |
| "weather" claimed but unmeasured | Renamed honestly; not attributed to unmeasured causes |

## Files
| File | Purpose |
|---|---|
| `01_eda_joint_V4.ipynb` | Part types → dimension decode → joint typing → **physical-joint collapse** → weight dedup → joint & equipment tables |
| `02_modelling_joint_V4.ipynb` | Grouped CV, ablation, one final test, permutation importance, intervals |
| `app.py` | Interface: enter planned joints from the drawing → per-joint hours → direct + indirect total with a range |

## Run
```bash
pip install pandas numpy scikit-learn xgboost matplotlib seaborn openpyxl streamlit joblib jupyter
# 1) Set DATA_PATH in 01_eda_joint_V4.ipynb, run all
# 2) Run 02_modelling_joint_V4.ipynb
# 3) streamlit run app.py
```

## How to report results (honestly)
- Headline: **MedAPE** and **WAPE** on unseen contracts, plus **within ±20/30%**.
- Report the **under-estimation rate** — under-quoting is the expensive error.
- **Never call R² "accuracy."**
- State the limits: hours per joint vary with crew skill, weather, accessibility and rework —
  none are recorded, so that spread is the accuracy ceiling.
- The indirect ~50% of hours are **hand-estimated in the source data**; the add-on reproduces
  historical practice, it does not validate it.

## Honest limitations for the thesis
1. No planned joint schedule exists; joints are reconstructed from labour records.
2. Indirect hours are human estimates, so their "actuals" are not ground truth.
3. Few contracts → limited independent data; grouped CV makes this visible rather than hiding it.
4. The ablation tests whether joint type really beats dimensions. **Run it and report what it
   says, even if dimensions win** — that is a finding, not a failure.
