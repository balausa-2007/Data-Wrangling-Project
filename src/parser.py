"""
parser.py - universal parser for statistical tables of the Bureau of National
Statistics of Kazakhstan (stat.gov.kz), saved as Excel (.xlsx) or CSV.

What it does (in simple words):
1. Reads a sheet as a plain grid of cells and "un-merges" merged cells.
2. Finds blocks: a block = header rows + data rows (one sheet can hold several).
3. Rebuilds the (multi-level) column header: year, quarter/month, sex, urban/rural.
4. Reads the hierarchy Region -> District from the indent of column A.
5. Converts the table to long format: one row = one cell of the original table.
6. Turns text values into numbers WITHOUT deleting anything: the original text
   stays in `value_raw`, the number goes to `value`, the reason for a missing
   value goes to `value_flag`.

The parser never changes raw files and does not decide what a region or a
sector is - that is the job of cleaning.py and geography.py.
"""

import logging
import re
from pathlib import Path

import numpy as np
import openpyxl
import pandas as pd
from openpyxl.utils import get_column_letter

logger = logging.getLogger("parser")

# ---------------------------------------------------------------------------
# CONFIGURATION (no file names or magic strings inside the functions)
# ---------------------------------------------------------------------------
CONFIG = {
    "skip_sheets": ["Метаданные", "Условные обозначения"],
    "metadata_sheet": "Метаданные",
    "metadata_keys": {
        "indicator_code": "Код статистического показателя",
        "indicator_name_meta": "Наименование статистического показателя",
        "unit_meta": "Единица измерения",
    },
    # Legend of the Bureau of National Statistics (sheet "Условные обозначения")
    "missing_markers": {
        "-": "absent",          # "явление отсутствует"
        "–": "absent",
        "—": "absent",
        "...": "no_data",       # "данные отсутствуют"
        "…": "no_data",
        "х": "confidential",    # Cyrillic "х"
        "x": "confidential",    # Latin "x"
    },
    # keys are written without spaces, dots and commas (see canonical_unit)
    "units": {
        "тысчеловек": "thousand persons",
        "тысяччеловек": "thousand persons",
        "тысчел": "thousand persons",
        "человек": "persons",
        "процент": "percent",
        "впроцентах": "percent",
        "%": "percent",
    },
    "sex": {"всего": "total", "мужчины": "male", "женщины": "female"},
    "area_type": {"город": "urban", "село": "rural"},
    "quarters": {"i": "Q1", "ii": "Q2", "iii": "Q3", "iv": "Q4"},
    "months": {
        "январь": "M01", "февраль": "M02", "март": "M03", "апрель": "M04",
        "май": "M05", "июнь": "M06", "июль": "M07", "август": "M08",
        "сентябрь": "M09", "октябрь": "M10", "ноябрь": "M11", "декабрь": "M12",
    },
    "note_start": r"^\s*(\d{1,2}\)|\*)",   # footnote lines: "1) text" or "* text"
}

YEAR_RE = re.compile(r"^\s*((?:19|20)\d{2})(?:\s*год)?\s*[\d\*]?\)?\s*$")
# footnote at the end of a label: "Туркестанская3)" -> '3', "2020 год*" -> '*'
FOOTNOTE_RE = re.compile(r"\s*(?:(?<![\d\-–(])(\d)\)|(\*))\s*$")


# ---------------------------------------------------------------------------
# SMALL HELPERS
# ---------------------------------------------------------------------------
def clean_label(value):
    """Return (clean_text, footnote_ref) for a header/row label.

    Removes line breaks, double spaces and a footnote marker at the end,
    e.g. 'Туркестанская3)' -> ('Туркестанская', '3'). The raw value is kept
    elsewhere, so nothing is lost.
    """
    if value is None:
        return None, None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    text = str(value).replace("\n", " ").replace("\xa0", " ")
    text = re.sub(r"\s+", " ", text).strip()
    footnote = None
    match = FOOTNOTE_RE.search(text)
    if match:
        footnote = match.group(1) or match.group(2)
        text = text[: match.start()].strip()
    return (text or None), footnote


def canonical_unit(text):
    """Map a unit text ('тыс. человек', 'в процентах', ...) to a standard name."""
    if text is None:
        return None
    key = re.sub(r"[\s\.,]+", "", str(text).lower())
    return CONFIG["units"].get(key)


def is_value_like(v):
    """True for numbers, numbers stored as text and missing-value markers."""
    if v is None or isinstance(v, bool):
        return False
    if isinstance(v, (int, float)):
        return True
    text = str(v).strip().lower()
    return text in CONFIG["missing_markers"] or re.fullmatch(r"-?\d+([.,]\d+)?", text) is not None


def is_year_like(v):
    """True for 2010, 2010.0, '2010', '2010 год', '2014 год2)'."""
    if v is None or isinstance(v, bool):
        return False
    if isinstance(v, (int, float)):
        return float(v).is_integer() and 1990 <= v <= 2100
    return YEAR_RE.match(str(v)) is not None


def to_period(label):
    """'I квартал' -> 'Q1', 'январь' -> 'M01', 'год' -> 'year', otherwise None."""
    low = str(label).lower().strip()
    if low == "год":
        return "year"
    if low in CONFIG["months"]:
        return CONFIG["months"][low]
    match = re.match(r"^(iv|iii|ii|i)\s*квартал", low)
    return CONFIG["quarters"][match.group(1)] if match else None


# ---------------------------------------------------------------------------
# STEP A: read a sheet as a grid
# ---------------------------------------------------------------------------
def read_grid_excel(ws, ws_formulas=None):
    """Return (grid, indents, formula_cells) for an openpyxl worksheet.

    `ws` was opened with data_only=True, so formula cells show the value that
    Excel calculated. `ws_formulas` (data_only=False) is only used to remember
    WHICH cells are formulas: they are derived numbers, not raw statistics.
    Merged cells are filled with the top-left value.
    """
    n_rows, n_cols = ws.max_row, ws.max_column
    grid = [[ws.cell(r, c).value for c in range(1, n_cols + 1)] for r in range(1, n_rows + 1)]
    formula_cells = set()
    if ws_formulas is not None:
        for r in range(1, n_rows + 1):
            for c in range(1, n_cols + 1):
                v = ws_formulas.cell(r, c).value
                if isinstance(v, str) and v.startswith("="):
                    formula_cells.add((r - 1, c - 1))
    indents = [int(ws.cell(r, 1).alignment.indent or 0) for r in range(1, n_rows + 1)]
    # pandas would show merged cells as NaN; here the top-left value is copied
    for rng in ws.merged_cells.ranges:
        top_left = ws.cell(rng.min_row, rng.min_col).value
        for r in range(rng.min_row, rng.max_row + 1):
            for c in range(rng.min_col, rng.max_col + 1):
                grid[r - 1][c - 1] = top_left
    return grid, indents, formula_cells


def read_grid_csv(path):
    """Return (grid, indents, formula_cells) for a CSV file. Indent = leading spaces // 2.

    NOTE: no CSV files exist in the current data set, so this branch is only
    covered by a unit test with a small example file.
    """
    df = pd.read_csv(path, header=None, dtype=object, encoding="utf-8-sig")
    df = df.astype(object).where(df.notna(), None)
    grid = df.values.tolist()
    indents = [(len(str(r[0])) - len(str(r[0]).lstrip(" "))) // 2 if r[0] is not None else 0 for r in grid]
    return grid, indents, set()


# ---------------------------------------------------------------------------
# STEP B: find blocks (header rows + data rows)
# ---------------------------------------------------------------------------
def classify_row(row):
    """Return 'blank', 'note', 'data' or 'header' for one row of the grid."""
    label = row[0]
    others = [v for v in row[1:] if v is not None and str(v).strip() != ""]
    label_text = str(label).strip() if label is not None else ""
    if not label_text and not others:
        return "blank"
    if label_text and re.match(CONFIG["note_start"], label_text):
        return "note"
    if label_text and others:
        year_share = np.mean([is_year_like(v) for v in others])
        value_share = np.mean([is_value_like(v) for v in others])
        if year_share < 0.5 and value_share >= 0.5:
            return "data"
    return "header"


def find_blocks(row_types):
    """Group consecutive data rows into blocks and attach the header rows above."""
    blocks, header_start, r = [], 0, 0
    while r < len(row_types):
        if row_types[r] != "data":
            r += 1
            continue
        start = r
        while r < len(row_types) and row_types[r] == "data":
            r += 1
        header_rows = [i for i in range(header_start, start) if row_types[i] == "header"]
        blocks.append({"header_rows": header_rows, "data_rows": list(range(start, r))})
        header_start = r
    return blocks


def collect_footnotes(grid, row_types):
    """Return {'3': 'text of footnote 3', ...} for one sheet (first text wins)."""
    notes = {}
    for r, kind in enumerate(row_types):
        if kind == "note" and grid[r][0] is not None:
            match = re.match(r"^\s*(\d{1,2}|\*)\)?\s*(.*)", str(grid[r][0]))
            if match:
                notes.setdefault(match.group(1), re.sub(r"\s+", " ", match.group(2)).strip())
    return notes


# ---------------------------------------------------------------------------
# STEP C: rebuild the column header of one block
# ---------------------------------------------------------------------------
def classify_level(labels):
    """Decide what one header row means: year, period, sex, area_type or other."""
    if not labels:
        return "empty"
    n = len(labels)
    if sum(bool(YEAR_RE.match(x)) for x in labels) / n >= 0.5:
        return "year"
    if sum(to_period(x) is not None for x in labels) / n >= 0.5:
        return "period"
    low = [x.lower() for x in labels]
    if "мужчины" in low or "женщины" in low:
        return "sex"
    if "город" in low and "село" in low:
        return "area_type"
    return "other"


def build_column_meta(grid, header_rows, data_rows):
    """Return (col_meta, block_unit, block_title).

    col_meta = {column_index: {year, period, sex, area_type, col_header_path,
    col_footnote_ref}} for every column that holds values in this block.
    """
    n_cols = len(grid[0])
    active = [j for j in range(1, n_cols) if any(is_value_like(grid[r][j]) for r in data_rows)]
    meta = {j: {"year": np.nan, "period": np.nan, "sex": np.nan, "area_type": np.nan,
                "col_header_path": [], "col_footnote_ref": np.nan} for j in active}
    block_unit, titles = None, []

    for r in header_rows:
        row = grid[r]
        non_empty = [v for v in row if v is not None and str(v).strip() != ""]
        # a unit may stand anywhere in the header (column A or on the right)
        for v in non_empty:
            if block_unit is None and canonical_unit(v):
                block_unit = str(v).strip()
        if non_empty and all(canonical_unit(v) for v in non_empty):
            continue                                   # unit-only row
        # text in column A (titles) is kept as the block title
        first, _ = clean_label(row[0])
        if first and "наименование" not in first.lower() and not canonical_unit(first):
            if first not in titles:
                titles.append(first)
        # labels of this header row for the active columns, filled to the right
        labels, notes, last = [], [], (None, None)
        for j in active:
            cleaned = clean_label(row[j])
            last = cleaned if cleaned[0] is not None else last
            labels.append(last[0])
            notes.append(last[1])
        kind = classify_level([x for x in labels if x])
        for j, label, note in zip(active, labels, notes):
            if label is None:
                continue
            if kind == "year":
                meta[j]["year"] = int(re.search(r"(?:19|20)\d{2}", label).group())
            elif kind == "period":
                meta[j]["period"] = to_period(label)
            elif kind == "sex":
                meta[j]["sex"] = CONFIG["sex"].get(label.lower(), label)
            elif kind == "area_type":
                meta[j]["area_type"] = CONFIG["area_type"].get(label.lower(), label)
            elif kind == "other":
                path = meta[j]["col_header_path"]
                if not path or path[-1] != label:
                    path.append(label)
            if note and kind in ("year", "period"):
                meta[j]["col_footnote_ref"] = note
    return meta, block_unit, " | ".join(titles) if titles else None


def merge_meta(new, old):
    """Fill gaps of the new block header with the previous block header.

    Used when a sub-header (e.g. 'Мужчины') splits a table: the new block keeps
    its own values (sex) and takes only the missing ones (year, period...).
    """
    # sex / area_type are inherited only if they differ between columns of the old
    # header (a column dimension). A constant value was a block label such as
    # 'Мужчины' and belongs to the old block only.
    varying = {key: len({old[j][key] for j in old if pd.notna(old[j][key])}) > 1
               for key in ("sex", "area_type")}
    merged = {}
    for j, fields in new.items():
        merged[j] = dict(fields)
        for key, value in fields.items():
            empty = (isinstance(value, list) and not value) or (not isinstance(value, list) and pd.isna(value))
            if key in varying and not varying[key]:
                continue
            if empty and j in old:
                merged[j][key] = old[j][key]
    return merged


def period_from_title(text):
    """Return (year, period) from a title text, or (None, None).

    '3 квартал 2015 года' -> (2015, 'Q3'),  'за 2018 год' -> (2018, 'year'),
    but 'за 2018-2024 гг' (a range) -> (None, None).
    """
    text = str(text)
    quarter = re.findall(r"(\d)\s*квартал\s+((?:19|20)\d{2})\s*года", text)
    if quarter:
        return int(quarter[-1][1]), "Q" + quarter[-1][0]
    annual = re.findall(r"за\s+((?:19|20)\d{2})\s*год", text)
    return (int(annual[-1]), "year") if annual else (None, None)


# ---------------------------------------------------------------------------
# STEP D: one block -> long table
# ---------------------------------------------------------------------------
def parse_block(grid, indents, block, meta, block_unit, block_title, notes, ctx, formula_cells):
    """Convert one block into a long DataFrame (melt) and attach column meta."""
    active = list(meta.keys())
    rows = []
    stack = {}                                          # indent level -> label
    for r in block["data_rows"]:
        label, footnote = clean_label(grid[r][0])
        level = indents[r]
        stack[level] = label
        for k in [k for k in stack if k > level]:       # forget deeper levels
            del stack[k]
        record = {
            "excel_row": r + 1,
            "row_level": level,
            "row_label_raw": grid[r][0],
            "row_label": label,
            "parent_label": stack.get(level - 1) if level > 0 else None,
            "row_path": " > ".join(stack[k] for k in sorted(stack)),
            "row_footnote_ref": footnote,
        }
        # some files write the unit inside the row label: "..., тыс. чел."
        tail = label.split(",")[-1] if label and "," in label else None
        record["row_unit_raw"] = tail if canonical_unit(tail) else None
        for j in active:
            record[j] = grid[r][j]
        rows.append(record)

    wide = pd.DataFrame(rows)
    id_cols = [c for c in wide.columns if c not in active]
    long = wide.melt(id_vars=id_cols, value_vars=active, var_name="excel_col", value_name="value_raw")

    # attach header info with map() - one dictionary per column property
    for field in ["year", "period", "sex", "area_type", "col_footnote_ref"]:
        long[field] = long["excel_col"].map({j: meta[j][field] for j in active})
    long["col_header_path"] = long["excel_col"].map({j: " | ".join(meta[j]["col_header_path"]) or None for j in active})
    long["source_cell"] = [get_column_letter(c + 1) + str(r) for c, r in zip(long["excel_col"], long["excel_row"])]
    long["unit_raw"] = long["row_unit_raw"].fillna(block_unit)
    long["block_title_raw"] = block_title
    long["row_footnote_text"] = long["row_footnote_ref"].map(notes)
    long["is_formula"] = [(r - 1, c) in formula_cells for r, c in zip(long["excel_row"], long["excel_col"])]

    # Year fallbacks, used only where the column header has no year:
    # 1) the row label ("3 квартал 2006 года", "2006 год"), 2) a title "за 2018 год"
    long["year"] = long["year"].astype(float)            # float, so that NaN can be filled below
    long["period"] = long["period"].astype(object)       # strings 'Q1', 'year', ...
    long["year_source"] = pd.Series(np.where(long["year"].notna(), "column_header", None), index=long.index, dtype=object)
    labels = long["row_label"].astype("string")
    quarter = labels.str.extract(r"^(\d)\s*квартал\s*((?:19|20)\d{2})")
    annual = labels.str.extract(r"^((?:19|20)\d{2})(?:\s*год)?\s*$")
    from_row = long["year_source"].isna() & (quarter[0].notna() | annual[0].notna()).to_numpy()
    if from_row.any():
        row_year = pd.to_numeric(quarter[1].fillna(annual[0])).astype(float)
        row_period = np.where(quarter[0].notna(), "Q" + quarter[0].astype(str), "year")
        long.loc[from_row, "year"] = row_year[from_row].to_numpy()
        long.loc[from_row, "period"] = row_period[from_row.to_numpy()]
        long.loc[from_row, "year_source"] = "row_label"
    title_info = long["col_header_path"].map(period_from_title)
    title_year = pd.to_numeric(title_info.map(lambda t: t[0])).astype(float)
    title_period = title_info.map(lambda t: t[1])
    from_title = long["year"].isna() & title_year.notna()
    if from_title.any():
        long.loc[from_title, "year"] = title_year[from_title].to_numpy()
        long.loc[from_title, "period"] = title_period[from_title].to_numpy()
        long.loc[from_title, "year_source"] = "header_title"
    long["period"] = long["period"].fillna("year")      # no period level -> annual columns
    for key, value in ctx.items():
        long[key] = value
    return long.drop(columns=["row_unit_raw"])


# ---------------------------------------------------------------------------
# STEP E: text -> numbers, nothing is deleted
# ---------------------------------------------------------------------------
def convert_values(df):
    """Add `value` (float) and `value_flag` (why it is missing). Keep `value_raw`."""
    raw_text = df["value_raw"].astype(str).str.strip().str.lower()
    is_empty = df["value_raw"].isna() | (raw_text == "")      # None or a cell with only spaces
    cleaned = raw_text.str.replace(",", ".", regex=False).where(~is_empty)
    df["value"] = pd.to_numeric(cleaned, errors="coerce")       # markers become NaN
    flag = raw_text.map(CONFIG["missing_markers"])              # '-' -> 'absent', ...
    flag = flag.where(~is_empty, "empty_cell")
    flag = flag.where(~(is_empty & df["is_formula"]), "formula_no_cached_value")
    unparsed = flag.isna() & df["value"].isna()
    df["value_flag"] = flag.where(~unparsed, "unparsed_text")
    # unit: the table itself wins; the metadata unit is only a fallback
    # (the metadata of some files contradicts the table, see validation later)
    df["unit_source"] = np.where(df["unit_raw"].notna(), "sheet", np.where(df["unit_meta"].notna(), "metadata", None))
    df["unit"] = df["unit_raw"].fillna(df["unit_meta"]).map(canonical_unit)
    return df


# ---------------------------------------------------------------------------
# STEP F: sheets, workbooks, folders
# ---------------------------------------------------------------------------
def read_metadata(wb):
    """Return indicator code / name / unit from the 'Метаданные' sheet (if any)."""
    result = {key: np.nan for key in CONFIG["metadata_keys"]}
    if CONFIG["metadata_sheet"] not in wb.sheetnames:
        return result
    for row in wb[CONFIG["metadata_sheet"]].iter_rows(values_only=True):
        # some titles contain double spaces ("Наименование  статистического..."),
        # so whitespace is normalised before comparing
        label = re.sub(r"\s+", " ", str(row[0])).strip() if row[0] is not None else ""
        for key, title in CONFIG["metadata_keys"].items():
            if label == title:
                result[key] = re.sub(r"\s+", " ", str(row[1])).strip() if row[1] is not None else np.nan
    return result


def parse_grid(grid, indents, ctx, formula_cells=frozenset()):
    """Parse one grid (a sheet) into a long DataFrame plus a small report dict."""
    row_types = [classify_row(row) for row in grid]
    blocks = find_blocks(row_types)
    notes = collect_footnotes(grid, row_types)
    pieces, previous = [], None
    for number, block in enumerate(blocks, start=1):
        meta, unit, title = build_column_meta(grid, block["header_rows"], block["data_rows"])
        no_year = all(pd.isna(m["year"]) for m in meta.values())
        if no_year and previous is not None and set(meta) == set(previous[0]):
            # a sub-header inside the table split the block: fill gaps from the old header
            logger.info("%s / %s block %s: header inherited from the previous block",
                        ctx["source_file"], ctx["source_sheet"], number)
            meta, unit = merge_meta(meta, previous[0]), unit or previous[1]
        previous = (meta, unit)
        piece = parse_block(grid, indents, block, meta, unit, title, notes, ctx, formula_cells)
        piece.insert(0, "block_id", number)
        pieces.append(piece)
    long = pd.concat(pieces, ignore_index=True) if pieces else pd.DataFrame()
    if not long.empty:
        long = convert_values(long)
    report = {
        "source_file": ctx["source_file"], "source_sheet": ctx["source_sheet"],
        "n_blocks": len(blocks), "n_long_rows": len(long),
        "years": f"{long['year'].min():.0f}-{long['year'].max():.0f}" if len(long) and long["year"].notna().any() else None,
        "has_sex": bool(len(long) and long["sex"].notna().any()),
        "has_row_hierarchy": bool(len(long) and (long["row_level"] > 0).any()),
        "n_formula_cells": int(long["is_formula"].sum()) if len(long) else 0,
        "unparsed_text": int((long["value_flag"] == "unparsed_text").sum()) if len(long) else 0,
    }
    return long, report


def parse_file(path):
    """Parse every data sheet of one Excel/CSV file. Returns (long_df, reports)."""
    path = Path(path)
    frames, reports = [], []
    try:
        if path.suffix.lower() == ".csv":
            grid, indents, formulas = read_grid_csv(path)
            ctx = {"source_file": path.name, "source_sheet": path.stem}
            long, rep = parse_grid(grid, indents, {**ctx, **read_metadata_empty()}, formulas)
            return long, [rep]
        wb = openpyxl.load_workbook(path, data_only=True)   # values Excel calculated
        wb_formulas = openpyxl.load_workbook(path)          # only to find formula cells
        metadata = read_metadata(wb)
        for ws in wb.worksheets:
            if ws.title in CONFIG["skip_sheets"]:
                continue
            try:
                grid, indents, formulas = read_grid_excel(ws, wb_formulas[ws.title])
                ctx = {"source_file": path.name, "source_sheet": ws.title, **metadata}
                long, rep = parse_grid(grid, indents, ctx, formulas)
                frames.append(long)
                reports.append(rep)
                logger.info("%s / %s: %s blocks, %s values", path.name, ws.title,
                            rep["n_blocks"], rep["n_long_rows"])
            except Exception as error:                  # one bad sheet must not stop the run
                logger.error("FAILED %s / %s: %s", path.name, ws.title, error)
                reports.append({"source_file": path.name, "source_sheet": ws.title, "error": str(error)})
    except Exception as error:
        logger.error("Cannot open %s: %s", path.name, error)
        reports.append({"source_file": path.name, "source_sheet": None, "error": str(error)})
    frames = [f for f in frames if not f.empty]
    return (pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()), reports


def read_metadata_empty():
    """Metadata placeholders for CSV files (they have no 'Метаданные' sheet)."""
    return {key: np.nan for key in CONFIG["metadata_keys"]}


def parse_directory(raw_dir, patterns=("*.xlsx", "*.csv")):
    """Parse all files under raw_dir (recursively). Returns (long_df, report_df)."""
    raw_dir = Path(raw_dir)
    files = sorted(p for pattern in patterns for p in raw_dir.rglob(pattern) if not p.name.startswith("~$"))
    logger.info("Found %s files in %s", len(files), raw_dir)
    frames, reports = [], []
    for path in files:
        long, rep = parse_file(path)
        frames.append(long)
        reports.extend(rep)
    long_all = pd.concat([f for f in frames if not f.empty], ignore_index=True)
    return long_all, pd.DataFrame(reports)
