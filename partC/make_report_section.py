import pandas as pd
from docx import Document
from docx.shared import Pt, Inches
from docx.enum.text import WD_ALIGN_PARAGRAPH

mo = pd.read_csv("results/moran_global.csv"); res = pd.read_csv("results/moran_residuals_after_region_means.csv")
bt = pd.read_csv("results/recommender_backtest.csv"); sens = pd.read_csv("results/recommender_weight_sensitivity.csv")
doc = Document()
st = doc.styles["Normal"]; st.font.name = "Times New Roman"; st.font.size = Pt(11)

def h(t): doc.add_heading(t, level=2)
def p(t): doc.add_paragraph(t)
def b(t): doc.add_paragraph(t, style="List Bullet")
def table(df, widths=None):
    t = doc.add_table(rows=1, cols=len(df.columns)); t.style = "Light Grid Accent 1"
    for i, c in enumerate(df.columns): t.rows[0].cells[i].text = str(c)
    for _, r in df.iterrows():
        cells = t.add_row().cells
        for i, v in enumerate(r): cells[i].text = str(v)
    doc.add_paragraph()
def fig(path, cap, w=6.3):
    doc.add_picture(path, width=Inches(w)); doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
    c = doc.add_paragraph(cap); c.alignment = WD_ALIGN_PARAGRAPH.CENTER; c.runs[0].italic = True

doc.add_heading("14. Advanced Part: Spatial Analysis, District Typology and Scoring Recommender", level=1)

h("14.1 Question and audience")
p("The earlier sections describe how many people work in each sector. They do not say whether the pattern has a geography, "
  "and whether it can help someone decide where to look for work. This part asks three questions for graduates and regional "
  "employment centres: (1) Are districts with a similar sector structure located next to each other? "
  "(2) Which types of districts exist? (3) Can a transparent score rank districts for a chosen sector, and does it predict anything?")

h("14.2 Data used and coverage")
p("The analysis uses the cleaned district employment table (persons, total sex, three sectors, 2016-2025), the district population table "
  "and the district boundary file. Only polygons with a candidate match to a district were used: 99 polygons (98 for 2025), which is 43% of the 226 "
  "districts with 2025 data. They cover 14 older regions and use 2017 boundaries. Districts of Turkestan, Abay, Zhetisu and Ulytau regions and the city districts of Almaty, "
  "Astana and Shymkent have no polygon. Therefore Moran's I and the maps cover only part of the country, while clustering and scoring use all districts with data. "
  "Sector share is calculated from the three-sector total (no independent district total is available). District values come from a household sample survey and are noisy for small districts.")

h("14.3 Geospatial analysis")
p("Global Moran's I measures whether similar values are located near each other (0 means no pattern, positive means clustering). "
  "Neighbours were defined as the 5 nearest district centroids (Queen contiguity as a robustness check, which leaves 2-3 isolated polygons). "
  "Significance uses 9,999 random permutations. Local Moran's I (LISA) then marks High-High and Low-Low clusters (5% level, no multiple-testing correction).")
t = mo[(mo.weights == "knn5")].copy()
t["Sector share"] = t.variable.map({"sh_svc": "Services", "sh_agri": "Agriculture", "sh_ind": "Industry & construction"})
t2 = t.pivot(index="Sector share", columns="year", values="I").round(2).reset_index(); t2.columns = ["Sector share", "Moran's I 2017", "Moran's I 2025"]
q = mo[(mo.weights == "queen") & (mo.year == 2025)].set_index("variable").I.round(2)
t2["Queen, 2025"] = t2["Sector share"].map({"Services": q["sh_svc"], "Agriculture": q["sh_agri"], "Industry & construction": q["sh_ind"]})
t2["p-value"] = "<0.001"
table(t2)
p("All three sector shares are strongly clustered in space, and agriculture most of all (I = 0.52 in 2025, 0.51 in 2017). "
  "The result is the same with Queen contiguity. LISA (Figure 8) shows where: high agricultural shares in the northern regions "
  "(North Kazakhstan, Pavlodar, Kostanay, Akmola), low agricultural shares in the west (Aktobe, Atyrau, Mangystau, Kyzylorda), "
  "and high industrial shares in the west (Aktobe, Mangystau, Atyrau). Of 98 districts, 19 are High-High and 18 Low-Low for agriculture, "
  "11 and 14 for industry, and 8 and 15 for services.")
fig("figures/C1_lisa_maps_2025.png", "Figure 8. Local spatial clusters of sector shares, 2025 (districts with matched polygons).")
p("Link to the ANOVA limitation (Section 9): the report states that spatial independence was not established. We tested it directly. "
  "After subtracting each region's mean, the remaining district differences show no positive spatial autocorrelation "
  "(Moran's I of residuals: agriculture " + f"{res.set_index('variable').I_resid['sh_agri']:.2f} (p = {res.set_index('variable').p_sim['sh_agri']:.2f}), "
  f"industry {res.set_index('variable').I_resid['sh_ind']:.2f} (p = {res.set_index('variable').p_sim['sh_ind']:.2f}), "
  f"services {res.set_index('variable').I_resid['sh_svc']:.2f} (p = {res.set_index('variable').p_sim['sh_svc']:.3f}), the services value is slightly negative). "
  "This means the spatial pattern is mostly a difference between regions, so a region grouping absorbs most of the dependence. "
  "This reduces, but does not remove, the concern, because the test covers only the 98 districts with polygons.")

h("14.4 District typology")
p("District types were found with k-means on three standardised variables for 2025: agriculture share, industry share and female share of employment (226 districts). "
  "Silhouette scores for k = 2..8 range between 0.32 and 0.38. The best value is k = 3 (0.38); we use k = 4 (0.34) because it separates an industry-heavy type that k = 3 merges. "
  "This is a judgement, and the clusters are not sharply separated. Stability was checked on 200 bootstrap resamples: mean adjusted Rand index 0.81 (5th percentile 0.63), so the types are reasonably stable.")
cp = pd.read_csv("results/cluster_profiles.csv")
cp = cp[["name", "n", "agri", "ind", "svc", "female", "median_emp"]].round(0)
cp.columns = ["Type", "Districts", "Agri %", "Industry %", "Services %", "Female %", "Median employed"]
cp = cp.astype({c: int for c in cp.columns if c != "Type"})
table(cp)
fig("figures/C2_clusters.png", "Figure 9. Choice of k, profile of the four district types and their map (districts with polygons).")
p("The service-dominated type contains all districts of Almaty, Astana and Shymkent (16 of 51), and the agrarian type is concentrated in the northern regions. "
  "Types therefore follow the regional pattern found in 14.3.")

h("14.5 Scoring recommender")
p("There is no data on vacancies, wages or applicants, so a collaborative recommender is not possible. We built a transparent scoring model instead. "
  "For a chosen sector, each district gets a score = 0.4 z(sector share) + 0.3 z(employment growth 2016-2025) + 0.3 z(sector employment per resident). "
  "Growth is winsorised at the 5th and 95th percentiles because a few districts show extreme changes (for example +700%), which may come from survey noise or administrative changes. "
  "Districts with fewer than 2,000 people employed in the sector are excluded, and at least two of the three components must exist. The weights are our assumption.")
fig("figures/C3_recommender_top10.png", "Figure 10. Top 10 districts per sector (2025) and how often each stays in the top 10 under 1,000 random weightings.", 6.5)
s = sens.copy(); s.columns = ["Sector", "Mean Jaccard overlap of top 10", "Minimum overlap", "Districts ranked"]
s = s.round(2); table(s)
p("Sensitivity to weights: with random weights the top 10 keeps 57-70% overlap on average with the default list, but in the worst case only 11-18%. "
  "The leaders are stable (for example Satpayev, Karazhal, Saran and Zhanaozen for industry stay in the top 10 in almost all random runs), while places 5-10 depend on the weights.")
p("Evaluation (backtest): we ranked districts using only information from 2020 (share, growth 2016-2020, employment per resident) and compared the ranking with actual employment growth 2020-2025. "
  "Baselines are the district with the largest sector employment and the highest sector share. Precision at 10 is the number of predicted top-10 districts that were really among the 10 fastest growing.")
b_ = bt.copy()
b_ = b_[["sector", "method", "n", "spearman", "perm_p", "precision_at_10"]].round(2)
b_.columns = ["Sector", "Method", "n", "Spearman", "Permutation p", "Precision@10"]
table(b_)
fig("figures/C4_backtest.png", "Figure 11. Backtest: correlation between the 2020 score and 2020-2025 employment growth.", 5.2)
p("The score does not predict future growth. For services the correlation is near zero (0.05, p = 0.50), and the simple baseline 'largest employment' is better (0.19, p = 0.01). "
  "For agriculture and industry the correlation is negative (-0.21 and -0.22, p < 0.03): districts that already have a high sector share or fast past growth tend to grow more slowly afterwards, "
  "which is consistent with mean reversion and with small starting numbers. Precision at 10 is zero or 0.1 for almost all methods, close to chance (about 0.06-0.11).")
p("Conclusion for the recommender: it is a descriptive ranking of where a sector is established today (large share, high employment per resident), not a forecast of where jobs will grow. "
  "We recommend using it only in that sense.")

h("14.6 Limitations")
for x in ["Polygons exist for 43% of districts and are dated 2017; some districts changed boundaries after 2017, and the 99 matches were checked by name only.",
          "Survey estimates for small districts are noisy; differences of a few hundred people should not be interpreted.",
          "Shares are based on three sectors only, not on total district employment.",
          "The recommender has no wage or vacancy data, uses weights chosen by us, and failed to predict growth in the backtest.",
          "The cluster number k = 4 is a judgement; k = 3 has a higher silhouette score.",
          "LISA uses a 5% threshold without correction for multiple tests; local results are indicative."]:
    b(x)

h("14.7 Recommendations")
b("Graduates: use the district types and the top lists to see where a sector is concentrated today, and check vacancies locally before moving. Do not read the list as a growth forecast.")
b("Regional employment centres: agricultural and industrial specialisations form regional blocks, so policies and training programmes are better planned for groups of neighbouring districts than for single districts.")
b("Next step: add wages and vacancy data and current boundaries, then repeat the evaluation.")
doc.save("Part_C_report_section.docx")
