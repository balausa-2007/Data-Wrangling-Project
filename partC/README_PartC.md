# Part C - Spatial analysis, district typology, scoring recommender

Run (Python 3.10+): `pip install pandas numpy geopandas libpysal esda scikit-learn scipy matplotlib python-docx`
then `python analysis_C.py` and `python make_report_section.py`.

Inputs in this folder (from Part A/B): `tableau_complete.csv`, `population.csv`, `district_boundaries_mapped.geojson`
(geoBoundaries / OpenStreetMap, ODbL, 2017 boundaries; only the 99 polygons with `mapping_status == candidate` are used).

Outputs: `results/` (Moran, LISA, clusters, recommender scores, backtest, sensitivity) and `figures/C1..C4`.
Random seeds are fixed (330), so results repeat. Runtime about 40 seconds.

Limits: polygons cover 98 of 226 districts (2025); the score is descriptive and did not predict 2020-2025 growth (see report section 14).
