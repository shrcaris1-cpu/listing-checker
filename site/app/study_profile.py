"""Study profile (JSON): format, column mapping, rules, breakdowns. Plus the default rules. No Streamlit here."""
import json

from checks import BREAKDOWNS, CHECKS, IDENTIFIERS, OPERATORS, UNIQUE_COLUMNS
from normalize import DATE_FORMATS, ROLES, VISIT_DATE, key

VERSION = 1
EDITOR_COLUMNS = ["type", "target", "op", "other", "min", "max", "values"]

# known vitals: (column/test names, plausible min, max, accepted units)
VITALS = {
    "sbp": (["sbp", "sysbp", "systolic", "systolicbp"], 70, 200, ["mmhg"]),
    "dbp": (["dbp", "diabp", "diastolic", "diastolicbp"], 40, 130, ["mmhg"]),
    "heart_rate": (["heartrate", "hr", "pulse"], 40, 150, ["bpm", "beatsmin", "min"]),
    "temp_c": (["tempc", "temp", "temperature"], 35, 41, ["c", "degc", "celsius"]),
    "weight_kg": (["weightkg", "weight"], 30, 250, ["kg"]),
}


class ProfileError(ValueError):
    pass


def default_rules(long):
    """Sensible starting rules for whatever is in the data. -> (rules, warnings)."""
    rules, warnings, known = [], [], {}
    if long.empty:
        return rules, warnings
    tests = list(dict.fromkeys(long["test"]))
    date_tests = list(dict.fromkeys(long.loc[long["kind"] == "date", "test"]))
    has = {c: (long[c] != "").any() for c in IDENTIFIERS}
    rules += [{"type": "required", "target": t} for t in [c for c in IDENTIFIERS if has[c]] + tests]
    for test in tests:
        if test in date_tests:
            continue
        for name, (aliases, lo, hi, units) in VITALS.items():
            if key(test) in aliases:
                found = {u for u in long.loc[long["test"] == test, "unit"].unique() if u}
                odd = sorted(u for u in found if key(u) not in units)
                if odd:
                    warnings.append(f"{test}: unit {', '.join(odd)} is not the expected one, so no default range "
                                    "or comparison was filled in.")
                else:
                    known[name] = test
                    rules.append({"type": "range", "target": test, "min": lo, "max": hi})
    if has["subject"] and has["visit"]:
        rules.append({"type": "unique", "columns": ["subject", "visit", "test"]})
    consent = next((t for t in date_tests if "consent" in key(t)), None)
    if consent and VISIT_DATE in date_tests:
        rules.append({"type": "date_order", "left": consent, "right": VISIT_DATE})
    if has["subject"] and has["visit"] and VISIT_DATE in date_tests:
        rules.append({"type": "ascending"})
    rules += [{"type": "no_future", "target": t} for t in date_tests]
    if "sbp" in known and "dbp" in known:
        rules.append({"type": "comparison", "left": known["dbp"], "op": "<", "right": known["sbp"]})
    return rules, warnings


def _number(value):
    """Editor cell -> number or None (empty cells arrive as None or NaN)."""
    if value is None or value == "" or value != value:
        return None
    value = float(value)
    return int(value) if value.is_integer() else value


def _text(value):
    return "" if value is None or value != value else str(value).strip()


def rules_to_rows(rules):
    rows = []
    for r in rules:
        row = dict.fromkeys(EDITOR_COLUMNS)
        row["type"] = r["type"]
        if r["type"] in ("date_order", "comparison"):
            row.update(target=r["left"], other=r["right"], op=r.get("op"))
        elif r["type"] == "unique":
            row["values"] = ", ".join(r["columns"])
        elif r["type"] != "ascending":
            row.update(target=r["target"], min=r.get("min"), max=r.get("max"))
            if r["type"] == "allowed":
                row["values"] = ", ".join(r["values"])
        rows.append(row)
    return rows


# ---- keeping the user's rules when the column mapping changes (works on editor rows, so half-typed rows survive) ----

def available_names(long, mapping):
    """Tests and identifiers a rule can point at with this mapping."""
    return set(long["test"]) | ({"subject", "site", "visit", "date"} & set(mapping.values()))


def row_names(row):
    kind = _text(row.get("type"))
    if kind == "ascending":
        return {VISIT_DATE, "subject"}
    if kind == "unique":
        return {v.strip() for v in _text(row.get("values")).split(",") if v.strip()} - {"test"}
    return {_text(row.get("target")), _text(row.get("other"))} - {""}


def describe_row(row):
    parts = [_text(row.get(k)) for k in ("type", "target", "op", "other", "values")]
    return " ".join(p for p in parts if p)


def carry_rows(rows, parked, seen, available, defaults):
    """After a mapping change. -> (rows to use, rows set aside because a name they use is gone, names seen so far).

    Set-aside rows come back when the name does. Default rules are added only for names never seen before,
    so a rule the user deleted is not brought back.
    """
    gone, new = seen - available, available - seen
    kept, set_aside = [], []
    for row in [*rows, *parked]:
        (set_aside if row_names(row) & gone else kept).append(row)
    have = {describe_row(r) for r in kept}
    kept += [r for r in rules_to_rows(defaults)
             if row_names(r) & new and row_names(r) <= available and describe_row(r) not in have]
    return kept, set_aside, seen | available


def rows_to_rules(rows):
    """Editor rows -> (rules, problems). Incomplete rows are left out and explained."""
    rules, problems = [], []
    for i, row in enumerate(rows, 1):
        kind = _text(row.get("type"))
        if not kind:
            continue
        target, other, op = _text(row.get("target")), _text(row.get("other")), _text(row.get("op"))
        values = [v.strip() for v in _text(row.get("values")).split(",") if v.strip()]
        if kind in ("date_order", "comparison"):
            rule = {"type": kind, "left": target, "right": other}
            if kind == "comparison":
                rule = {"type": kind, "left": target, "op": op, "right": other}
        elif kind == "unique":
            rule = {"type": kind, "columns": values}
        elif kind == "ascending":
            rule = {"type": kind}
        elif kind == "range":
            rule = {"type": kind, "target": target, "min": _number(row.get("min")), "max": _number(row.get("max"))}
        elif kind == "allowed":
            rule = {"type": kind, "target": target, "values": values}
        else:
            rule = {"type": kind, "target": target}
        try:
            validate_rule(rule)
        except ProfileError as e:
            problems.append(f"Rule row {i} is not used: {e}")
        else:
            rules.append(rule)
    return rules, problems


def validate_rule(rule):
    def need(ok, message):
        if not ok:
            raise ProfileError(message)

    def name(field):
        need(isinstance(rule.get(field), str) and rule[field], f"'{field}' is missing")

    need(isinstance(rule, dict) and rule.get("type") in list(CHECKS), "unknown rule type")
    kind = rule["type"]
    if kind in ("date_order", "comparison"):
        name("left")
        name("right")
        if kind == "comparison":
            need(rule.get("op") in list(OPERATORS), "choose an operator")
    elif kind == "unique":
        columns = rule.get("columns")
        need(isinstance(columns, list) and columns and all(c in UNIQUE_COLUMNS for c in columns),
             f"list key columns from: {', '.join(UNIQUE_COLUMNS)}")
    elif kind != "ascending":
        name("target")
        if kind == "range":
            limits = [rule.get("min"), rule.get("max")]
            need(all(v is None or (isinstance(v, (int, float)) and not isinstance(v, bool) and v == v) for v in limits),
                 "min and max must be numbers")
            need(any(v is not None for v in limits), "give a min or a max")
        if kind == "allowed":
            values = rule.get("values")
            need(isinstance(values, list) and values and all(isinstance(v, str) for v in values),
                 "list the allowed values")


def make(fmt, mapping, rules, breakdowns, date_format="auto"):
    return {"version": VERSION, "format": fmt, "date_format": date_format, "mapping": dict(mapping), "rules": list(rules),
            "breakdowns": [b for b in BREAKDOWNS if b in breakdowns]}


def dumps(profile):
    return json.dumps(profile, indent=2, ensure_ascii=False, allow_nan=False) + "\n"


def loads(text):
    """Parse and validate a profile (it is an untrusted file). Raises ProfileError."""
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):
        raise ProfileError("The profile is not valid JSON.") from None
    if not isinstance(data, dict) or data.get("version") != VERSION:
        raise ProfileError(f"Not a version {VERSION} study profile.")
    if data.get("format") not in ("wide", "long"):
        raise ProfileError("'format' must be 'wide' or 'long'.")
    data.setdefault("date_format", "auto")  # profiles saved before this choice existed
    if data["date_format"] not in list(DATE_FORMATS):
        raise ProfileError(f"'date_format' must be one of: {', '.join(DATE_FORMATS)}.")
    mapping = data.get("mapping")
    if not isinstance(mapping, dict) or not all(r in ROLES for r in mapping.values()):
        raise ProfileError("'mapping' must give each column a known role.")
    rules = data.get("rules")
    if not isinstance(rules, list):
        raise ProfileError("'rules' must be a list.")
    for rule in rules:
        validate_rule(rule)
    breakdowns = data.get("breakdowns")
    if not isinstance(breakdowns, list) or not all(b in list(BREAKDOWNS) for b in breakdowns):
        raise ProfileError("'breakdowns' must list known breakdown names.")
    return {k: data[k] for k in ("version", "format", "date_format", "mapping", "rules", "breakdowns")}
