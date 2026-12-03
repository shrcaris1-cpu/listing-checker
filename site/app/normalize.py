"""Read any CSV and turn it into ONE long table, whatever its shape. No Streamlit here.

Long table columns: line, record, subject, site, visit, visit_order, date, test, value, unit, kind
  line   = line in the CSV file where the record starts (header = line 1)
  record = what comparisons work on: one CSV line (wide), or one subject + visit (long)
  kind   = "value" for measurements, "date" for date columns (the visit date is the test "visit_date")
"""
import csv
import io
import re

import pandas as pd

ROLES = ["subject", "site", "visit", "visit_number", "date", "other_date", "measurement",
         "test", "value", "unit", "keep", "ignore"]
SINGLE_ROLES = ["subject", "site", "visit", "visit_number", "date", "test", "value", "unit"]
VISIT_DATE = "visit_date"
MISSING_TOKENS = ["", "na", "n/a", "nan", "null"]
# "auto" reads only unambiguous dates; a slash order is used only when the user picks it
DATE_FORMATS = {"auto": None, "DD/MM/YYYY": "%d/%m/%Y", "MM/DD/YYYY": "%m/%d/%Y", "YYYY/MM/DD": "%Y/%m/%d"}
SLASH_DATE = r"\d{1,4}/\d{1,2}/\d{1,4}"
LONG_COLUMNS = ["line", "record", "subject", "site", "visit", "visit_order", "date", "test", "value", "unit", "kind"]

# column names (lower case, letters and digits only), best match first
NAMES = {
    "subject": ["usubjid", "subjid", "subjectid", "subject", "patientid", "patient", "participantid"],
    "site": ["siteid", "site", "siteno", "centre", "center"],
    "visit": ["visit", "visitname", "avisit", "visitlabel"],
    "visit_number": ["visitnum", "avisitn", "visitn"],
    "date": ["visitdate", "vsdtc", "lbdtc", "visitdt", "adt", "date"],
    "test": ["vstestcd", "lbtestcd", "testcd", "paramcd", "test", "testname", "parameter", "analyte", "vstest", "lbtest"],
    "value": ["vsorres", "lborres", "orres", "value", "result", "aval", "vsstresn", "lbstresn"],
    "unit": ["vsorresu", "lborresu", "orresu", "unit", "units", "vsstresu", "lbstresu"],
}


def key(name):
    return re.sub(r"[^a-z0-9]", "", str(name).lower())


def read_table(data):
    """bytes -> (DataFrame of text cells indexed by CSV line number, list of warnings). Raises ValueError."""
    warnings = []
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("latin-1")
        warnings.append("The file is not UTF-8; it was read as Latin-1. Check accented characters.")
    if "\x00" in text:
        raise ValueError("This does not look like a text CSV file (it contains binary data).")
    reader = csv.reader(io.StringIO(text, newline=""))
    rows, lines, end = [], [], 0
    try:
        for row in reader:
            start, end = end + 1, reader.line_num  # a quoted cell may span several lines
            if row:
                rows.append(row)
                lines.append(start)
    except csv.Error as e:
        raise ValueError(f"Could not read the CSV near line {end + 1}: {e}") from None
    if not rows:
        raise ValueError("The file is empty.")

    header, rows, lines = rows[0], rows[1:], lines[1:]
    columns = []
    for i, name in enumerate(header, 1):
        base = name.strip() or f"column_{i}"
        new, n = base, 2
        while new in columns:
            new, n = f"{base}_{n}", n + 1
        columns.append(new)
    if columns != header:
        warnings.append("Blank or repeated column names were renamed.")
    width = len(columns)
    uneven = [line for line, row in zip(lines, rows) if len(row) != width]
    if uneven:
        warnings.append(f"{len(uneven)} line(s) have the wrong number of cells (first: line {uneven[0]}); "
                        "extra cells were dropped and absent ones treated as blank.")
        rows = [(row + [""] * width)[:width] for row in rows]
    return pd.DataFrame(rows, columns=columns, index=pd.Index(lines, name="csv_line"), dtype=object), warnings


def clean(series):
    """Strip text and turn 'missing' tokens into ''."""
    s = series.astype(str).str.strip()
    return s.mask(s.str.lower().isin(MISSING_TOKENS), "")


def numbers(series):
    return pd.to_numeric(series, errors="coerce")


# A full date for the ISO reader: 2025-06-17 (also . or space, or 20250617), with an optional time.
# Without this, pandas reads "2025" as 1 January and "2025-06" as 1 June: a value the file never contained.
FULL_ISO = r"(?:\d{8}|\d{4}(?:-\d{1,2}-|\.\d{1,2}\.| \d{1,2} )\d{1,2})(?:[T ].*)?"

_M = r"(?:0?[1-9]|1[0-2]|JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)"
_D = r"(?:0?[1-9]|[12]\d|3[01])"
_U = r"(?:UNK|UN|UK|NK|XX|\?\?)"  # "unknown" placeholders
_Y = r"(?:19|20)\d\d"
INCOMPLETE_DATE = "|".join([
    _Y,                                   # 2025
    rf"{_Y}[-/](?:{_M}|{_U})",            # 2025-06, 2025-UNK
    rf"{_Y}[-/]{_U}[-/](?:{_D}|{_U})",    # 2025-UN-17
    rf"{_Y}[-/]{_M}[-/]{_U}",             # 2025-06-UN
    rf"{_Y}---\d\d",                       # 2025---17 (SDTM: month unknown)
    r"--\d\d(?:-\d\d)?",                   # --06-17 (SDTM: year unknown)
    rf"(?:{_M}|{_U})[-/ ]{_Y}",           # Jun-2025, 06/2025
    rf"{_U}[-/ ](?:{_M}|{_U})[-/ ]{_Y}",  # UN-Jun-2025
    rf"{_D}[-/ ]{_U}[-/ ]{_Y}",           # 17-UNK-2025
])


def incomplete_dates(series):
    """True where a cell is a date with a part missing or marked unknown."""
    s = series.astype(str).str.strip().str.upper()
    return s.str.fullmatch(INCOMPLETE_DATE).fillna(False).astype(bool)


def dates(series, date_format="auto"):
    """ISO dates (2025-06-17, with optional time), 17-Jun-2025, and the slash order the user chose, if any.
    Day/month orders that can be confused are never guessed."""
    s = series.astype(str).str.strip()
    # pandas' ISO parser also accepts 2025/06/17, so slashes are kept away from it: they count only when chosen
    full = s.str.fullmatch(FULL_ISO).fillna(False).astype(bool)
    out = pd.to_datetime(s.where(full, ""), format="ISO8601", errors="coerce", utc=True)
    for fmt in ("%d-%b-%Y", DATE_FORMATS[date_format]):
        left = out.isna() & (s != "")
        if fmt and left.any():
            out = out.fillna(pd.to_datetime(s[left], format=fmt, errors="coerce", utc=True))
    return out.dt.tz_localize(None)


def slash_dates(series):
    """True where a cell looks like 03/04/2025 (or 2025/04/03)."""
    return series.astype(str).str.strip().str.fullmatch(SLASH_DATE).fillna(False).astype(bool)


def _date_like(series):
    other = slash_dates(series) | incomplete_dates(series)
    return dates(series).where(~other, pd.Timestamp(0))  # for guessing roles only, never for checks


def _mostly(series, parse):
    s = clean(series)
    s = s[s != ""].head(500)
    return len(s) > 0 and parse(s).notna().mean() >= 0.5


def _find(columns, role, taken):
    for wanted in NAMES[role]:
        for c in columns:
            if c not in taken and key(c) == wanted:
                return c
    return None


def guess_format(df):
    columns = list(df.columns)
    test = _find(columns, "test", ())
    value = _find(columns, "value", {test})
    if test and value:
        names = clean(df[test])
        if names.nunique() < max(len(names), 2):  # names repeat
            return "long"
    return "wide"


def guess_mapping(df, fmt):
    columns, mapping = list(df.columns), {}
    roles = ["subject", "site", "visit", "visit_number", "date"] + (["test", "value", "unit"] if fmt == "long" else [])
    for role in roles:
        found = _find(columns, role, mapping)
        if found:
            mapping[found] = role
    for c in columns:
        if c in mapping:
            continue
        k = key(c)
        if ("date" in k or k.endswith("dtc")) and _mostly(df[c], _date_like):
            mapping[c] = "other_date"
        elif fmt == "wide" and _mostly(df[c], numbers) and not k.endswith("id"):
            mapping[c] = "measurement"
        else:
            mapping[c] = "keep"
    return {c: mapping[c] for c in columns}


def mapping_problems(fmt, mapping):
    """Reasons the mapping cannot be used for checks."""
    roles = list(mapping.values())
    problems = [f"More than one column is marked '{r}'." for r in SINGLE_ROLES if roles.count(r) > 1]
    if fmt == "long":
        problems += [f"Long format needs a column marked '{r}'." for r in ("test", "value") if r not in roles]
    elif not {"measurement", "date", "other_date"} & set(roles):
        problems.append("Mark at least one column as a measurement or a date.")
    return problems


def normalize(df, fmt, mapping):
    """Build the long table. Only columns present in df are used."""
    mapping = {c: r for c, r in mapping.items() if c in df.columns}
    col = {}
    for c, r in mapping.items():
        col.setdefault(r, c)
    blank = pd.Series("", index=df.index, dtype=object)
    text = lambda role: df[col[role]].astype(str).str.strip() if role in col else blank
    base = pd.DataFrame({"line": df.index, "subject": text("subject"), "site": text("site"),
                         "visit": text("visit"), "date": text("date")}, index=df.index)
    number = numbers(text("visit_number")) if "visit_number" in col else numbers(
        base["visit"].str.extract(r"(\d+)", expand=False))
    base["visit_order"] = number

    parts = []

    def add(test, value, unit, kind):
        parts.append(base.assign(test=test, value=value, unit=unit, kind=kind, _pos=range(len(base)), _col=len(parts)))

    if fmt == "long":
        if "test" in col and "value" in col:
            name = text("test")
            add(name.mask(name == "", "(blank test)"), clean(df[col["value"]]), text("unit"), "value")
    else:
        for c, r in mapping.items():
            if r == "measurement":
                add(c, clean(df[c]), "", "value")
    if "date" in col:
        add(VISIT_DATE, clean(df[col["date"]]), "", "date")
    for c, r in mapping.items():
        if r == "other_date":
            add(c, clean(df[c]), "", "date")
    if not parts:
        return pd.DataFrame(columns=LONG_COLUMNS)
    long = pd.concat(parts, ignore_index=True).sort_values(["_pos", "_col"], kind="stable").reset_index(drop=True)

    by_line = long["line"].astype(str)
    if fmt == "long":
        when = long["visit"].mask(long["visit"] == "", long["date"])
        grouped = (long["subject"] != "") & (when != "")
        long["record"] = (long["subject"] + "\x1f" + when).where(grouped, by_line)
    else:
        long["record"] = by_line
    return long[LONG_COLUMNS]


# ---- showing untrusted file content safely ----

def esc(text):
    """File content shown inside Markdown must stay plain text (a column name could otherwise load a remote image)."""
    return re.sub(r"([\\`*_{}\[\]()<>#+\-.!|~:$])", r"\\\1", str(text))


def safe_csv(frame):
    """CSV for download; cells that a spreadsheet would run as a formula get a leading quote."""
    def safe(v):
        formula = isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r") and pd.isna(pd.to_numeric(v, errors="coerce"))
        return "'" + v if formula else v
    return frame.apply(lambda column: column.map(safe)).to_csv(index=False)
