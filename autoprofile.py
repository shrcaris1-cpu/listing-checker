"""Describe every column of any CSV. Works without a column mapping. No Streamlit here."""
from normalize import clean, dates, incomplete_dates, numbers

PROFILE_COLUMNS = ["column", "type", "missing_%", "distinct", "min", "median", "max", "top_values", "possible_outliers"]


def profile_columns(df, date_format="auto"):
    """-> list of dicts (all values text or numbers of one kind per key, so tables display safely)."""
    out = []
    for name in df.columns:
        s = clean(df[name])
        present = s[s != ""]
        row = dict.fromkeys(PROFILE_COLUMNS, "")
        row.update(column=name, type="empty", distinct=int(present.nunique()),
                   **{"missing_%": round(100 * (1 - len(present) / len(s)), 1) if len(s) else 0.0})
        if len(present):
            x, when = numbers(present), dates(present, date_format)
            if x.notna().mean() >= 0.9:
                x = x[x.abs() != float("inf")].dropna()
                row.update(type="number", min=f"{x.min():g}", median=f"{x.median():g}", max=f"{x.max():g}")
                q1, q3 = x.quantile(0.25), x.quantile(0.75)
                spread = 1.5 * (q3 - q1)
                far = x[(x < q1 - spread) | (x > q3 + spread)] if spread > 0 else x.iloc[:0]
                if len(far):
                    lines = ", ".join(map(str, far.index[:5]))
                    row["possible_outliers"] = f"{len(far)} (lines {lines}{', ...' if len(far) > 5 else ''})"
            elif when.notna().any() and (when.notna() | incomplete_dates(present)).mean() >= 0.9:
                partial = int((when.isna() & incomplete_dates(present)).sum())
                when = when.dropna()  # min and max come from full dates only
                row.update(type="date", min=str(when.min().date()), max=str(when.max().date()))
                if partial:
                    row["top_values"] = f"{partial} incomplete date(s)"
            else:
                counts = present.value_counts()
                category = len(counts) <= 20 or len(counts) <= len(present) / 2
                row["type"] = "category" if category else "text"
                if category:
                    row["top_values"] = ", ".join(f"{v} ({n})" for v, n in counts.head(5).items())
        out.append(row)
    return out
