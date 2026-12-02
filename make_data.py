"""Generate SYNTHETIC vitals data with known, recorded errors.

Writes data/demo_vitals.csv and data/injected_errors.csv.
'csv_line' in the error list is the line number in the CSV file (header = line 1,
first data row = line 2), the same numbering the checks report. Fixed seed: output is identical every run.
"""
import random
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

N_SUBJECTS, N_VISITS = 40, 5
SITES = ["S01", "S02", "S03", "S04"]
OUT = Path(__file__).parent / "data"


def clean_rows(rng):
    rows = []
    for i in range(1, N_SUBJECTS + 1):
        consent = date(2025, 1, 1) + timedelta(days=rng.randint(0, 180))
        d = consent + timedelta(days=rng.randint(3, 10))
        weight = rng.uniform(55, 110)
        for v in range(1, N_VISITS + 1):
            sbp = rng.randint(105, 145)
            rows.append({
                "subject_id": f"SUBJ-{i:03d}", "site": SITES[(i - 1) % len(SITES)],
                "visit": f"V{v}", "visit_date": d.isoformat(), "consent_date": consent.isoformat(),
                "sbp": sbp, "dbp": rng.randint(60, min(90, sbp - 20)),
                "heart_rate": rng.randint(55, 95), "temp_c": round(rng.uniform(36.2, 37.4), 1),
                "weight_kg": round(weight + rng.uniform(-0.5, 0.5), 1),
            })
            d += timedelta(days=rng.randint(25, 31))
    return pd.DataFrame(rows)


def main():
    rng = random.Random(42)
    df = clean_rows(rng)
    errors = []
    subjects = rng.sample(range(1, N_SUBJECTS + 1), 15)  # one error per subject: no interactions

    def row_of(subj, visit):
        return int(df.index[(df.subject_id == f"SUBJ-{subj:03d}") & (df.visit == f"V{visit}")][0])

    def inject(subj, visit, column, value, error_type):
        r = row_of(subj, visit)
        df.loc[r, column] = value
        errors.append((r, column, error_type))
        return r

    s = iter(subjects)
    for col in ["sbp", "heart_rate", "temp_c", "weight_kg"]:
        inject(next(s), rng.randint(1, 5), col, None, "missing_value")
    for col, val in [("sbp", 250), ("dbp", 25), ("heart_rate", 15), ("temp_c", 45.2), ("weight_kg", 300.0)]:
        inject(next(s), rng.randint(1, 5), col, val, "out_of_range")
    # DBP >= SBP: one clearly higher, one equal
    for visit, (sbp, dbp) in [(2, (95, 118)), (3, (80, 80))]:
        subj = next(s)
        df.loc[row_of(subj, visit), ["sbp", "dbp"]] = [sbp, dbp]
        errors.append((row_of(subj, visit), "dbp", "dbp_ge_sbp"))
    # visit before consent: pull a V1 date to 5 days before consent
    s3 = next(s); r = row_of(s3, 1)
    before = (date.fromisoformat(df.loc[r, "consent_date"]) - timedelta(days=5)).isoformat()
    inject(s3, 1, "visit_date", before, "visit_before_consent")
    # dates out of order: swap V2 and V3 dates, so V3 is earlier than V2
    s4 = next(s); r2, r3 = row_of(s4, 2), row_of(s4, 3)
    df.loc[r2, "visit_date"], df.loc[r3, "visit_date"] = df.loc[r3, "visit_date"], df.loc[r2, "visit_date"]
    errors.append((r3, "visit_date", "dates_not_ascending"))
    # future date on the last visit
    inject(next(s), 5, "visit_date", "2030-01-15", "future_date")
    # duplicate subject+visit: append a copy of a V2 row (the copy is the flagged row)
    s6 = next(s); df = pd.concat([df, df.loc[[row_of(s6, 2)]]], ignore_index=True)
    errors.append((len(df) - 1, "subject_id+visit", "duplicate_visit"))

    df = df.astype({c: "Int64" for c in ["sbp", "dbp", "heart_rate"]})  # no "122.0" where a blank forced floats
    OUT.mkdir(exist_ok=True)
    df.to_csv(OUT / "demo_vitals.csv", index=False)
    pd.DataFrame(sorted((r + 2, c, t) for r, c, t in errors), columns=["csv_line", "column", "error_type"]).to_csv(OUT / "injected_errors.csv", index=False)
    print(f"{len(df)} rows, {df.subject_id.nunique()} subjects, {len(errors)} injected errors")


if __name__ == "__main__":
    main()
