# Kazakhstan Labour Market Analysis

**CSS 330 — Data Wrangling and Visualization | SDU University**

## Overview

This project prepares official Kazakhstan labour market statistics for statistical analysis, geographical visualization and dashboard development. Part A focuses on raw data collection, reusable parsing, cleaning, geographical standardization, integration and quality assurance.

## Data sources and licensing

| Source | Data | Terms |
| --- | --- | --- |
| [Bureau of National Statistics — Employment and Unemployment](https://stat.gov.kz/ru/industries/labor-and-income/stat-empt-unempl/) | Employment, unemployment, labour force, youth, self-employment and economic sectors (XLSX dynamic tables) | Reuse with source attribution; see [official terms](https://stat.gov.kz/ru/description/) |
| [Bureau of National Statistics](https://stat.gov.kz/) | Annual population workbook `611101 Численность населения (по годам).xlsx` | See official terms; exact workbook URL not recorded |
| [geoBoundaries](https://www.geoboundaries.org/) — OpenStreetMap / Wambacher | Kazakhstan ADM2 boundaries, 2017 | Open Data Commons Open Database License 1.0 (ODbL); [attribution and terms](https://www.openstreetmap.org/copyright) |

Boundary metadata: `data/raw/boundaries/kazakhstan_adm2_metadata.json`. Boundary ID: `KAZ-ADM2-9891525`. The source inventory records filenames and SHA-256 hashes. The saved source register still marks statistical licensing as pending; consult the official terms before redistribution.

## Processing workflow

1. **Collect and inspect:** preserve raw Excel files, inventory sources, identify duplicate files and compare table structures. The current inventory contains 19 unique workbooks.
2. **Parse:** use OpenPyXL to inspect merged cells and indentation; reconstruct multi-level headers and region–district hierarchies.
3. **Transform:** use Pandas to reshape wide tables into long format and standardize annual, quarterly and monthly periods.
4. **Clean:** normalize labels and footnotes, convert recognized missing markers to NaN, standardize compatible units (thousands of persons to persons), preserve original values and flag suspicious records.
5. **Standardize geography:** use composite region–district identifiers and a crosswalk covering Shymkent (2018) and Abai, Zhetisu and Ulytau (2022).
6. **Integrate:** match population by normalized geography and year; evaluate district polygon matches without accepting uncertain matches automatically.
7. **Validate and export:** check duplicates, missing values, units, geographical keys, percentage ranges and sector consistency; save the final dataset and audit reports.

## Results and quality assurance

| Metric | Result |
| --- | ---: |
| Final observations | 291,676 |
| Exact duplicate rows (previous notebook check) | 0 |
| Missing statistical values | 51,405 (17.62%) |
| Non-missing statistical values | 240,271 |
| Unknown units (validation report) | 2,345 |
| Unresolved geography (validation report) | 128 |
| Percentage values outside 0–100 | 1 |
| Population matching coverage (reported evaluation subset) | 27,981 / 52,065 (53.74%) |
| Boundary candidates (not verified matches) | 99 / 174 (56.90%) |

Sector validation compares agriculture + industry and construction + services against aggregate employment for comparable annual country and regional observations in persons (2016–2025). The comparison assumes unspecified sex in aggregate totals represents both sexes.

| Sector consistency status | Groups |
| --- | ---: |
| Match | 186 |
| Mismatch | 2 |
| Incomplete | 6 |
| Total | 194 |

Both mismatches occur in 2017 (Kazakhstan and Atyrau Region), with a recorded difference of −7 persons. They are retained for review rather than silently corrected.

## Repository structure

```text
Data-Wrangling-Project/
├── Kazakhstan_Employment_Clean.ipynb
├── README.md
├── requirements.txt
├── src/
│   ├── parser.py
│   ├── cleaning.py
│   ├── geography.py
│   ├── population_parser.py
│   ├── population_polygons.py
│   └── run_parser_demo.py
├── tests/
│   ├── test_parser.py
│   └── test_cleaning.py
└── data/
    ├── raw/          # Original workbooks and boundary inputs
    ├── reference/    # Population and mapping references
    └── clean/        # Final data, audit reports and intermediate outputs
```

The shared repository may contain only selected deliverables. Raw inputs and intermediate files are retained locally and are required for full pipeline reproduction.

## Installation

```bash
git clone https://github.com/balausa-2007/Data-Wrangling-Project.git
cd Data-Wrangling-Project
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

On Windows, activate the environment with `.venv\\Scripts\\activate` instead.

### Use the final dataset

The full CSV is too large for ordinary GitHub file uploads. If the ZIP is included, extract it into `data/clean/`:

```bash
unzip data/clean/employment_final.zip -d data/clean/
```

If it is not included, request the final archive from the data preparation team member.

```python
import pandas as pd

df = pd.read_csv("data/clean/employment_final.csv", low_memory=False)
print(df.shape)
print(df[["year", "geo_level", "indicator", "unit", "value"]].head())
```

### Reproduce the pipeline

Restore the original raw inputs and required reference/intermediate files in their original directories. Open `Kazakhstan_Employment_Clean.ipynb` in VS Code with the Jupyter extension, select the `.venv` kernel, and use **Restart → Run All**. Internet access may be required for downloading boundary data. Run tests from the repository root:

```bash
python -m pytest tests -q
```

Some tests require local raw datasets. Dependency versions are not pinned; exact environment reproduction is not guaranteed.

## Key deliverables

| File (under `data/clean/` unless noted) | Purpose |
| --- | --- |
| `employment_final.csv` / `employment_final.zip` | Final long-format dataset |
| `final_cleaning_log.csv` | Consolidated cleaning audit |
| `geographic_crosswalk.csv` | Geographic normalization |
| `district_boundaries_mapped.geojson` | Historical district polygons and candidate mappings |
| `population_final_coverage.csv` | Population matching coverage |
| `sector_consistency_report.csv` | Sector validation results |
| `validation_report.csv` | Data quality summary |
| `sources_review.csv` | Source inventory and review |
| `data/reference/population.csv` | Population reference |

## Data dictionary (selected fields)

| Field | Meaning |
| --- | --- |
| `year`, `period`, `period_type` | Reporting time and frequency |
| `region`, `district`, `geo_level`, `geo_key` | Geographic hierarchy and identifier |
| `sex`, `age_group`, `economic_sector` | Demographic and economic dimensions |
| `indicator`, `value`, `unit` | Statistical measure, numeric value and unit |
| `value_original`, `unit_original`, `value_raw` | Original values and units for traceability |
| `source_file`, `source_sheet`, `source_cell` | Original workbook provenance |
| `population`, `final_population_match` | Population integration and match status |
| `review_required`, `geo_status`, `value_flag` | Quality and review indicators |

## Analysis guidelines and limitations

- Do not interpret NaN as zero or sum incompatible units, indicators, time frequencies or geographic levels.
- Avoid double counting totals and demographic or sector breakdowns.
- Population matching is incomplete; restrict population-based calculations to appropriate matched observations.
- The 2017 polygons do not represent all modern administrative divisions. Candidate matches are not confirmed joins.
- Unknown units, unresolved geography and out-of-range percentages require review before analytical use.
- No artificial imputation or arbitrary outlier correction was applied.

## Contribution and acknowledgements

Part A provides the data foundation for the team's analysis, visualization, dashboard and data storytelling stages. Statistical data are credited to the Bureau of National Statistics of Kazakhstan; geographical data are credited to geoBoundaries, OpenStreetMap contributors and Wambacher as specified in the source metadata.

This README documents the data preparation component, not the completion of other team members' deliverables.
