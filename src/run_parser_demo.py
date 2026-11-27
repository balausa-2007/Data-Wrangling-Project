"""Demo: run the parser on all raw files and save the long table."""
import logging
import sys
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_DIR / "src"))
import parser as P

RAW_DIR = PROJECT_DIR / "data" / "raw"
OUT_FILE = PROJECT_DIR / "data" / "clean" / "parsed_raw_long.csv"
REPORT_FILE = PROJECT_DIR / "data" / "clean" / "parse_report.csv"

logging.basicConfig(level=logging.WARNING)

long_all, report = P.parse_directory(RAW_DIR)

print(long_all.shape)                  # rows x columns
print(long_all.head())
long_all.info()
print(long_all["value_flag"].value_counts(dropna=False))

long_all.to_csv(OUT_FILE, index=False, encoding="utf-8-sig")
report.to_csv(REPORT_FILE, index=False, encoding="utf-8-sig")
print("Saved:", OUT_FILE)