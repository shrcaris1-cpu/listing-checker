"""Rules -> findings, on the long table made by normalize.py. Pure pandas: no Streamlit.

A rule is a dict, for example {"type": "range", "target": "sbp", "min": 70, "max": 200}.
Only the rules whose breakdown is ticked run. One finding per problem: rows that repeat the same
problem for a subject + visit are grouped, and ALL their CSV lines are listed.
"""
from datetime import date
from functools import partial

import pandas as pd

from normalize import VISIT_DATE, dates, incomplete_dates, numbers

BREAKDOWNS = {"profile": "Data profile", "missing": "Missing values", "range": "Range checks",
              "duplicates": "Duplicates", "dates": "Date checks", "custom": "Custom rules",
              "subject": "Per-subject view", "site": "Per-site summary", "charts": "Distributions"}
OPERATORS = {"<": "lt", "<=": "le", ">": "gt", ">=": "ge", "=": "eq"}
IDENTIFIERS = ["subject", "site", "visit"]
UNIQUE_COLUMNS = ["subject", "site", "visit", "date", "test"]
FINDING_COLUMNS = ["csv_lines", "site", "subject", "visit", "test", "check", "value", "message"]
_EMIT = ["line", "subject", "site", "visit", "test", "value"]


def _emit(rows, check, message):
    """rows of the long table -> raw findings. message: str, or a function of one row."""
    out = rows[_EMIT].copy()
    out["check"] = check
    out["message"] = [message(r) for r in rows.itertuples()] if callable(message) else message
    return out


def _invalid(rows, parsed, kind):
    bad = rows[(rows["value"] != "") & parsed.isna()]
    return _emit(bad, "invalid_value", lambda r: f"{r.test} '{r.value}' is not a valid {kind}")


def check_required(long, rules, today, notes, parse):
    out = []
    for rule in rules:
        target = rule["target"]
        if target in IDENTIFIERS:
            rows = long.drop_duplicates("line")
            rows = rows[rows[target] == ""].assign(test=target, value="")
        else:
            rows = long[(long["test"] == target) & (long["value"] == "")]
        out.append(_emit(rows, "missing_value", f"{target} is missing"))
    return out


def check_range(long, rules, today, notes, parse):
    out = []
    for rule in rules:
        rows = long[long["test"] == rule["target"]]
        x = numbers(rows["value"])
        out.append(_invalid(rows, x, "number"))
        lo, hi = rule.get("min"), rule.get("max")
        bad = pd.Series(False, index=rows.index)
        if lo is not None:
            bad |= x < lo
        if hi is not None:
            bad |= x > hi
        limits = f"{'' if lo is None else f'{lo:g}'}–{'' if hi is None else f'{hi:g}'}"
        out.append(_emit(rows[bad], "out_of_range", lambda r: f"{r.test} {r.value} outside {limits}"))
    return out


def check_unique(long, rules, today, notes, parse):
    out = []
    base = long[long["kind"] == "value"]  # date columns repeat on every line of long data
    if base.empty:
        base = long
    for rule in rules:
        columns = rule["columns"]
        rows = base if "test" in columns else base.drop_duplicates("line")
        key_columns = [c for c in columns if c != "test"]
        if key_columns:
            rows = rows[(rows[key_columns] != "").all(axis=1)]
        dup = rows[rows.duplicated(columns, keep=False)].copy()
        if dup.empty:
            continue
        label = " + ".join(columns)
        # name the tests only when just SOME of a subject+visit's tests are repeated
        mine = base.merge(dup[["subject", "visit"]].drop_duplicates())  # only these need grouping: fast on big files
        all_tests = mine.groupby(["subject", "visit"])["test"].agg(lambda s: frozenset(s))
        repeated = dup.groupby(["subject", "visit"])["test"].agg(lambda s: frozenset(s))
        names = {k: "" if v == all_tests[k] else ", ".join(sorted(v)) for k, v in repeated.items()}
        dup["test"] = [names[k] for k in zip(dup["subject"], dup["visit"])]
        dup["value"] = ""
        out.append(_emit(dup.drop_duplicates("line"), "duplicate", f"{label} appears more than once"))
    return out


def _invalid_date(rows, parsed, parse):
    """Findings for cells that are not a full date: incomplete ones and unreadable ones. Neither is ever filled in."""
    chosen = parse.keywords["date_format"]
    partial = incomplete_dates(rows["value"]) & parsed.isna()
    return [_emit(rows[partial], "incomplete_date",
                  lambda r: f"{r.test} '{r.value}' is an incomplete date; it is not filled in or compared"),
            _invalid(rows[~partial], parsed[~partial],
                     "date (use YYYY-MM-DD)" if chosen == "auto" else f"date (use {chosen} or YYYY-MM-DD)")]


def check_date_order(long, rules, today, notes, parse):
    out = []
    for rule in rules:
        first, second = rule["left"], rule["right"]
        a, b = long[long["test"] == first], long[long["test"] == second]
        for rows in (a, b):
            out += _invalid_date(rows, parse(rows["value"]), parse)
        # two date columns sit on the same line; a date held as a long-format test is matched by record
        on = "line" if (a["kind"] == "date").all() and (b["kind"] == "date").all() else "record"
        earlier = a.drop_duplicates(on).set_index(on)["value"]
        paired = b.assign(other=b[on].map(earlier))
        paired = paired[paired["other"].notna()]
        bad = paired[parse(paired["value"]) < parse(paired["other"])]
        out.append(_emit(bad, "date_order", lambda r: f"{second} {r.value} is before {first} {r.other}"))
    return out


def check_ascending(long, rules, today, notes, parse):
    rows = long[long["test"] == VISIT_DATE]
    when = parse(rows["value"])
    out = _invalid_date(rows, when, parse)
    t = rows.assign(when=when)
    t = t[(t["subject"] != "") & t["when"].notna()]
    if t["visit_order"].isna().any():
        notes.append("Visit order: some visits have no visit number or digits in their label, "
                     "so 'dates ascending' skipped them.")
    t = t.dropna(subset=["visit_order"])
    latest = t.groupby(["subject", "visit_order"])["when"].max()  # sorted by subject, then visit order
    previous = latest.groupby(level="subject").shift().rename("previous")
    t = t.join(previous, on=["subject", "visit_order"])
    bad = t[t["when"] < t["previous"]]
    out.append(_emit(bad, "dates_not_ascending",
                     lambda r: f"visit date {r.value} is earlier than the previous visit's ({r.previous.date()})"))
    return out


def check_no_future(long, rules, today, notes, parse):
    out = []
    for rule in rules:
        rows = long[long["test"] == rule["target"]]
        when = parse(rows["value"])
        out += _invalid_date(rows, when, parse)
        out.append(_emit(rows[when > pd.Timestamp(today)], "future_date",
                         lambda r: f"{r.test} {r.value} is in the future"))
    return out


def check_allowed(long, rules, today, notes, parse):
    out = []
    for rule in rules:
        target, allowed = rule["target"], [str(v).strip() for v in rule["values"]]
        if target in IDENTIFIERS:
            rows = long.drop_duplicates("line")
            rows = rows.assign(test=target, value=rows[target])
        else:
            rows = long[long["test"] == target]
        bad = rows[(rows["value"] != "") & ~rows["value"].isin(allowed)]
        out.append(_emit(bad, "not_allowed", lambda r: f"{r.test} '{r.value}' is not an allowed value"))
    return out


def check_comparison(long, rules, today, notes, parse):
    out = []
    for rule in rules:
        left, op, right = rule["left"], rule["op"], rule["right"]
        a, b = long[long["test"] == left], long[long["test"] == right]
        for rows in (a, b):
            out.append(_invalid(rows, numbers(rows["value"]), "number"))
        first_a, first_b = a.drop_duplicates("record"), b.drop_duplicates("record").set_index("record")["value"]
        paired = first_a.assign(other=first_a["record"].map(first_b))
        x, y = numbers(paired["value"]), numbers(paired["other"])
        bad = paired[x.notna() & y.notna() & ~getattr(x, OPERATORS[op])(y)]
        if bad.empty:
            continue
        # list every line that carries either side of the failed comparison
        wanted = bad.set_index("record")
        lines = []
        for test, value_column in ((left, "value"), (right, "other")):
            side = long[(long["test"] == test) & long["record"].isin(wanted.index)]
            side = side[side["value"] == side["record"].map(wanted[value_column])]
            lines.append(side)
        both = pd.concat(lines)
        both = both.assign(test=left, value=both["record"].map(wanted["value"]), other=both["record"].map(wanted["other"]))
        out.append(_emit(both, "comparison",
                         lambda r: f"expected {left} {op} {right}, but {left} is {r.value} and {right} is {r.other}"))
    return out


# rule type -> (breakdown it belongs to, function)
CHECKS = {
    "required": ("missing", check_required),
    "range": ("range", check_range),
    "unique": ("duplicates", check_unique),
    "date_order": ("dates", check_date_order),
    "ascending": ("dates", check_ascending),
    "no_future": ("dates", check_no_future),
    "allowed": ("custom", check_allowed),
    "comparison": ("custom", check_comparison),
}


def rule_names(rule):
    """Tests / identifiers a rule refers to."""
    kind = rule["type"]
    if kind in ("date_order", "comparison"):
        return [rule["left"], rule["right"]]
    if kind == "unique":
        return [c for c in rule["columns"] if c != "test"]
    if kind == "ascending":
        return [VISIT_DATE, "subject"]
    return [rule["target"]]


def run_checks(long, rules, breakdowns, today=None, date_format="auto"):
    """-> (findings DataFrame with FINDING_COLUMNS, notes). Rules whose columns are absent are skipped and noted."""
    today = today or date.today()
    parse = partial(dates, date_format=date_format)
    notes, raw = [], []
    available = set(long["test"]) | {c for c in IDENTIFIERS + ["date"] if (long[c] != "").any()}
    for kind, (breakdown, check) in CHECKS.items():
        if breakdown not in breakdowns:
            continue
        usable = []
        for rule in (r for r in rules if r["type"] == kind):
            absent = [n for n in rule_names(rule) if n not in available]
            if absent:
                notes.append(f"Skipped a '{kind}' rule: no data for {', '.join(absent)}.")
            else:
                usable.append(rule)
        if usable:
            raw += check(long, usable, today, notes, parse)
    raw = [r for r in raw if not r.empty]
    if not raw:
        return pd.DataFrame(columns=FINDING_COLUMNS), notes
    found = pd.concat(raw, ignore_index=True)
    # without both a subject and a visit we cannot tell that two lines are the same problem
    found["alone"] = found["line"].where((found["subject"] == "") | (found["visit"] == ""), 0)
    grouped = (found.groupby(["check", "test", "value", "subject", "visit", "alone"], sort=False)
               .agg(site=("site", "first"), message=("message", "first"),
                    lines=("line", lambda s: sorted(set(s))))
               .reset_index())
    grouped["first"] = grouped["lines"].str[0]
    grouped["csv_lines"] = [", ".join(map(str, x)) for x in grouped["lines"]]
    grouped = grouped.sort_values(["first", "test", "check"], kind="stable")
    return grouped[FINDING_COLUMNS].reset_index(drop=True), notes
