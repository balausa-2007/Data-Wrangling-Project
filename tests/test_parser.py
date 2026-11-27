"""Tests for src/parser.py. A tiny Excel file is built in a temporary folder."""
import sys
from pathlib import Path

import numpy as np
import openpyxl
import pytest
from openpyxl.styles import Alignment

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import parser as P   # noqa: E402


@pytest.fixture
def small_workbook(tmp_path):
    """Two-level header (year over sex), Region -> District by indent, markers, footnote."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Показатель"
    ws["A2"] = "Уровень безработицы1)"
    ws["A3"] = "в процентах"
    ws["B4"], ws["E4"] = "2024", "2025 год2)"
    ws.merge_cells("B4:D4")
    ws.merge_cells("E4:G4")
    for col, name in zip("BCDEFG", ["всего", "мужчины", "женщины"] * 2):
        ws[f"{col}5"] = name
    rows = [
        ("Республика Казахстан", 0, [4.8, 4.5, 5.1, 4.6, 4.3, 5.0]),
        ("Область Абай3)", 0, ["-", "-", "-", "...", "-", "-"]),
        ("Абайский район", 1, ["-", "-", "-", "4,8", "4.2", "5.5"]),
        ("г.Шымкент", 0, [4.0, 3.9, 4.1, 4.2, 4.1, 4.3]),
        ("Абайский район", 1, [4.1, 4.0, 4.2, 4.6, 4.5, 4.7]),
    ]
    for i, (label, indent, values) in enumerate(rows, start=6):
        ws.cell(i, 1, label).alignment = Alignment(indent=indent)
        for j, v in enumerate(values, start=2):
            ws.cell(i, j, v)
    ws["A12"] = "1) Данные сформированы по итогам выборочного обследования."
    ws["A13"] = "3) С 2022 года образована область Абай."
    path = tmp_path / "small.xlsx"
    wb.save(path)
    return path


def test_header_levels_are_rebuilt(small_workbook):
    long, _ = P.parse_file(small_workbook)
    assert len(long) == 5 * 6                                   # 5 rows x 6 value columns
    assert set(long["year"]) == {2024, 2025}
    assert set(long["sex"]) == {"total", "male", "female"}
    assert long["col_footnote_ref"].dropna().unique().tolist() == ["2"]   # '2025 год2)'


def test_region_district_hierarchy(small_workbook):
    long, _ = P.parse_file(small_workbook)
    districts = long[long["row_label"] == "Абайский район"]
    assert sorted(districts["parent_label"].unique()) == ["Область Абай", "г.Шымкент"]
    assert districts["row_level"].eq(1).all()


def test_markers_footnotes_and_numbers(small_workbook):
    long, _ = P.parse_file(small_workbook)
    abai = long[long["row_label"] == "Область Абай"]
    assert abai["row_footnote_ref"].eq("3").all()
    assert "образована область Абай" in abai["row_footnote_text"].iloc[0]
    assert set(abai["value_flag"].dropna()) == {"absent", "no_data"}
    assert abai["value"].isna().all()
    comma = long[(long["row_label"] == "Абайский район") & (long["value_raw"] == "4,8")]
    assert comma["value"].iloc[0] == pytest.approx(4.8)        # decimal comma converted
    assert (long["unit"] == "percent").all()


def test_original_text_is_preserved(small_workbook):
    long, _ = P.parse_file(small_workbook)
    assert "Область Абай3)" in set(long["row_label_raw"])      # raw label untouched
    assert "-" in set(long["value_raw"])                        # raw marker untouched


def test_label_and_unit_helpers():
    assert P.clean_label("Туркестанская3)") == ("Туркестанская", "3")
    assert P.clean_label("Население (15-34)") == ("Население (15-34)", None)   # not a footnote
    assert P.clean_label("2020 год*") == ("2020 год", "*")
    assert P.canonical_unit("тыс. человек ") == "thousand persons"
    assert P.canonical_unit("в процентах") == "percent"
    assert P.to_period("III квартал ") == "Q3"


def test_csv_branch(tmp_path):
    path = tmp_path / "t.csv"
    path.write_text(",2024,2025\nРеспублика Казахстан,1.5,2.5\n  Район,-,3\n", encoding="utf-8")
    long, _ = P.parse_file(path)
    assert len(long) == 4 and long["year"].notna().all()
    assert long["value_flag"].eq("absent").sum() == 1
