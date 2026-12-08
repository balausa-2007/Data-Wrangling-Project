"""Part C - Geospatial analysis, district typology and scoring recommender.

Run:  python analysis_C.py
Inputs (same folder): tableau_complete.csv, population.csv, district_boundaries_mapped.geojson
Outputs: results/*.csv, results/summary.json, figures/*.png
Only polygons with mapping_status == 'candidate' (99 districts, 2017 boundaries) are used for maps and Moran's I.
"""
import json
import warnings
import numpy as np
import pandas as pd
import geopandas as gpd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from libpysal.weights import KNN, Queen
from esda.moran import Moran, Moran_Local
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score, adjusted_rand_score
from sklearn.preprocessing import StandardScaler
from scipy.stats import spearmanr

warnings.filterwarnings("ignore")
RNG = np.random.default_rng(330)
SECTORS = ["Agriculture", "Industry and construction", "Services"]
SHORT = {"Agriculture": "agri", "Industry and construction": "ind", "Services": "svc"}
PERMS = 9999
SUMMARY = {}

plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False})
C_HH, C_LL, C_HL, C_LH, C_NS = "#B2182B", "#2166AC", "#EF8A62", "#67A9CF", "#E0E0E0"

# ---------------------------------------------------------------- 1. data
t = pd.read_csv("tableau_complete.csv")
d = t[t.geo_level == "district"].copy()
tot = d[d.sex == "total"]
wide = tot.pivot_table(index=["geo_key", "region", "year"], columns="sector", values="value").reset_index()
wide = wide.rename(columns={k: "n_" + v for k, v in SHORT.items()})
size = tot.groupby(["geo_key", "year"]).sector_total.first().rename("emp_total").reset_index()
wide = wide.merge(size, on=["geo_key", "year"])
for k, v in SHORT.items():
    wide["sh_" + v] = wide["n_" + v] / wide.emp_total * 100
# female share of employment (needs both sexes)
sx = d[d.sex.isin(["male", "female"])].groupby(["geo_key", "year", "sex"]).value.sum().unstack()
sx["female_share"] = sx.female / (sx.female + sx.male) * 100
wide = wide.merge(sx[["female_share"]].reset_index(), on=["geo_key", "year"], how="left")
pop = pd.read_csv("population.csv")[["geo_key", "year", "population"]]
wide = wide.merge(pop, on=["geo_key", "year"], how="left")
wide["emp_per_cap"] = wide.emp_total / wide.population
wide.to_csv("results/district_year_table.csv", index=False)

gdf = gpd.read_file("district_boundaries_mapped.geojson")
gdf = gdf[gdf.mapping_status == "candidate"][["geo_key", "shapeName", "geometry"]].reset_index(drop=True)
gdf_plot_crs = 6933  # equal-area, used only for drawing
SUMMARY["polygons_used"] = int(len(gdf))
SUMMARY["districts_2025"] = int(wide[wide.year == 2025].geo_key.nunique())
SUMMARY["districts_2025_with_polygon"] = int(wide[(wide.year == 2025)].geo_key.isin(gdf.geo_key).sum())
SUMMARY["districts_2025_with_population"] = int(wide[(wide.year == 2025)].population.notna().sum())


def snapshot(year):
    return wide[wide.year == year].set_index("geo_key")


# ---------------------------------------------------------------- 2. Moran's I / LISA
def build_weights(g, kind):
    proj = g.to_crs(6933)
    if kind == "knn5":
        pts = proj.copy()
        pts["geometry"] = proj.geometry.centroid
        return KNN.from_dataframe(pts, k=5)
    return Queen.from_dataframe(proj, silence_warnings=True)


def lisa_classes(ml, p=0.05):
    q = ml.q
    cl = np.where(ml.p_sim < p, q, 0)  # 1 HH, 2 LH, 3 LL, 4 HL
    return np.select([cl == 1, cl == 2, cl == 3, cl == 4], ["HH", "LH", "LL", "HL"], "ns")


moran_rows, lisa_store = [], {}
for year in (2017, 2025):
    snap = snapshot(year)
    g = gdf[gdf.geo_key.isin(snap.index)].copy().reset_index(drop=True)
    for var in ("sh_svc", "sh_agri", "sh_ind"):
        g[var] = snap.loc[g.geo_key, var].values
    for kind in ("knn5", "queen"):
        w = build_weights(g, kind)
        w.transform = "r"
        for var in ("sh_svc", "sh_agri", "sh_ind"):
            mi = Moran(g[var].values, w, permutations=PERMS)
            moran_rows.append(dict(year=year, variable=var, weights=kind, n=len(g), islands=len(w.islands),
                                   I=mi.I, E_I=mi.EI, z=mi.z_sim, p_sim=mi.p_sim))
            if kind == "knn5":
                ml = Moran_Local(g[var].values, w, permutations=999, seed=330)
                g[f"lisa_{var}"] = lisa_classes(ml)
    lisa_store[year] = g
moran = pd.DataFrame(moran_rows)
moran.to_csv("results/moran_global.csv", index=False)

# does the ANOVA assumption (spatial independence) hold? Moran's I of residuals after removing region means
g25 = lisa_store[2025].merge(snapshot(2025)[["region"]].reset_index(), on="geo_key")
w25 = build_weights(g25, "knn5"); w25.transform = "r"
res_rows = []
for var in ("sh_svc", "sh_agri", "sh_ind"):
    resid = g25[var] - g25.groupby("region")[var].transform("mean")
    mi = Moran(resid.values, w25, permutations=PERMS)
    res_rows.append(dict(variable=var, I_resid=mi.I, p_sim=mi.p_sim, n=len(g25)))
pd.DataFrame(res_rows).to_csv("results/moran_residuals_after_region_means.csv", index=False)

out = []
for year, g in lisa_store.items():
    for var in ("sh_svc", "sh_agri", "sh_ind"):
        tmp = g[["geo_key", var, f"lisa_{var}"]].rename(columns={var: "value", f"lisa_{var}": "cluster"})
        tmp["variable"], tmp["year"] = var, year
        out.append(tmp)
pd.concat(out).to_csv("results/lisa_clusters.csv", index=False)

# --- figure 1: LISA maps 2025
titles = {"sh_svc": "Services share", "sh_agri": "Agriculture share", "sh_ind": "Industry & construction share"}
cmap = {"HH": C_HH, "LL": C_LL, "HL": C_HL, "LH": C_LH, "ns": C_NS}
fig, axes = plt.subplots(1, 3, figsize=(15, 3.4))
base = gdf.to_crs(gdf_plot_crs)
for ax, var in zip(axes, titles):
    g = lisa_store[2025].to_crs(gdf_plot_crs)
    base.plot(ax=ax, color="#F7F7F7", edgecolor="#CCCCCC", linewidth=0.3)
    for c, col in cmap.items():
        sub = g[g[f"lisa_{var}"] == c]
        if len(sub):
            sub.plot(ax=ax, color=col, edgecolor="white", linewidth=0.3)
    mrow = moran[(moran.year == 2025) & (moran.variable == var) & (moran.weights == "knn5")].iloc[0]
    ax.set_title(f"{titles[var]}, 2025\nMoran's I = {mrow.I:.2f} (p = {mrow.p_sim:.3f})", fontsize=10)
    ax.set_axis_off()
handles = [plt.Rectangle((0, 0), 1, 1, color=cmap[c]) for c in ("HH", "LL", "HL", "LH", "ns")]
fig.legend(handles, ["High-High", "Low-Low", "High-Low", "Low-High", "Not significant"], loc="lower center", ncol=5, frameon=False)
fig.suptitle("Local spatial clusters (LISA, 5 nearest neighbours, p<0.05) - only districts with matched 2017 polygons", fontsize=11)
fig.tight_layout(rect=(0, 0.05, 1, 0.95))
fig.savefig("figures/C1_lisa_maps_2025.png", dpi=200, bbox_inches="tight")
plt.close(fig)

# ---------------------------------------------------------------- 3. clustering (all districts, 2025)
s25 = snapshot(2025).reset_index()
feat = ["sh_agri", "sh_ind", "female_share"]
X = s25.dropna(subset=feat).copy()
Z = StandardScaler().fit_transform(X[feat])
sil = {}
for k in range(2, 9):
    lab = KMeans(k, n_init=20, random_state=330).fit_predict(Z)
    sil[k] = silhouette_score(Z, lab)
K = 4  # chosen for interpretability; silhouette for all k reported
km = KMeans(K, n_init=50, random_state=330).fit(Z)
X["cluster"] = km.labels_
# stability: adjusted Rand index between full fit and 200 bootstrap refits
aris = []
for b in range(200):
    idx = RNG.choice(len(Z), len(Z), replace=True)
    kb = KMeans(K, n_init=10, random_state=b).fit(Z[idx])
    aris.append(adjusted_rand_score(km.labels_, kb.predict(Z)))
SUMMARY["cluster_k"] = K
SUMMARY["silhouette_by_k"] = {int(k): round(v, 3) for k, v in sil.items()}
SUMMARY["cluster_bootstrap_ARI_mean"] = round(float(np.mean(aris)), 3)
SUMMARY["cluster_bootstrap_ARI_p5"] = round(float(np.percentile(aris, 5)), 3)
prof = X.groupby("cluster").agg(n=("geo_key", "size"), agri=("sh_agri", "mean"), ind=("sh_ind", "mean"),
                                svc=("sh_svc", "mean"), female=("female_share", "mean"),
                                median_emp=("emp_total", "median"))
# name clusters from the profile
names = {}
for c, r in prof.iterrows():
    if r.agri == prof.agri.max():
        names[c] = "Agrarian"
    elif r.ind == prof.ind.max():
        names[c] = "Industry-heavy"
    elif r.svc == prof.svc.max():
        names[c] = "Service-dominated"
    else:
        names[c] = "Mixed"
if len(set(names.values())) < K:  # fallback to unique labels
    names = {c: f"Type {c + 1}" for c in prof.index}
prof["name"] = prof.index.map(names)
X["cluster_name"] = X.cluster.map(names)
prof.round(2).to_csv("results/cluster_profiles.csv")
X[["geo_key", "region", "sh_agri", "sh_ind", "sh_svc", "female_share", "emp_total", "cluster", "cluster_name"]].to_csv("results/district_clusters_2025.csv", index=False)
# how do clusters relate to regions? (is typology just a region effect?)
SUMMARY["cluster_sizes"] = {names[c]: int(n) for c, n in prof.n.items()}

fig, axes = plt.subplots(1, 3, figsize=(15, 3.4), gridspec_kw={"width_ratios": [1, 1.3, 1.5]})
ax = axes[0]
ax.plot(list(sil), list(sil.values()), marker="o", color="#2166AC")
ax.axvline(K, ls="--", color="grey")
ax.set(xlabel="k", ylabel="Silhouette", title="Choice of k")
ax = axes[1]
pm = prof[["agri", "ind", "svc", "female"]].copy()
pm.index = [f"{names[c]} (n={int(prof.n[c])})" for c in pm.index]
pm.columns = ["Agriculture %", "Industry %", "Services %", "Female %"]
im = ax.imshow(pm.values, cmap="Blues", aspect="auto")
ax.set_xticks(range(4)); ax.set_xticklabels(pm.columns, rotation=30, ha="right")
ax.set_yticks(range(len(pm))); ax.set_yticklabels(pm.index)
for i in range(pm.shape[0]):
    for j in range(pm.shape[1]):
        ax.text(j, i, f"{pm.values[i, j]:.0f}", ha="center", va="center", color="black" if pm.values[i, j] < 60 else "white")
ax.set_title("Cluster profiles (mean of districts)")
ax = axes[2]
gm = gdf.merge(X[["geo_key", "cluster_name"]], on="geo_key", how="left").to_crs(gdf_plot_crs)
pal = dict(zip(sorted(set(names.values())), ["#1B9E77", "#D95F02", "#7570B3", "#E7298A"]))
gdf.to_crs(gdf_plot_crs).plot(ax=ax, color="#F7F7F7", edgecolor="#CCC", linewidth=0.3)
for nm, col in pal.items():
    gm[gm.cluster_name == nm].plot(ax=ax, color=col, edgecolor="white", linewidth=0.3)
ax.legend([plt.Rectangle((0, 0), 1, 1, color=c) for c in pal.values()], list(pal), frameon=False, loc="upper left", bbox_to_anchor=(0.0, -0.02), ncol=2, fontsize=8)
ax.set_axis_off(); ax.set_title("District types 2025 (districts with polygons)")
fig.tight_layout()
fig.savefig("figures/C2_clusters.png", dpi=200, bbox_inches="tight")
plt.close(fig)

# ---------------------------------------------------------------- 4. recommender
MIN_EMP = 2000  # below this, sample-survey estimates are too noisy


def zs(s):
    return (s - s.mean()) / s.std(ddof=0)


def growth(sec_col, y0, y1):
    a, b = snapshot(y0)[sec_col], snapshot(y1)[sec_col]
    j = pd.concat([a, b], axis=1, keys=["a", "b"]).dropna()
    j = j[j.a >= MIN_EMP]
    g = ((j.b / j.a) - 1) * 100
    return g.clip(g.quantile(0.05), g.quantile(0.95))  # winsorised: survey noise / reclassification outliers (e.g. +700%)


def score_table(year, sec, w=(0.4, 0.3, 0.3), base_year=2016):
    sh, n = "sh_" + SHORT[sec], "n_" + SHORT[sec]
    snap = snapshot(year)
    gr = growth(n, base_year, year)
    df = pd.DataFrame({"share": snap[sh], "n": snap[n], "per_cap": snap[n] / snap.population, "growth": gr})
    df = df[df.n >= MIN_EMP]
    comp = pd.DataFrame({"share": zs(df.share), "growth": zs(df.growth), "per_cap": zs(df.per_cap)})
    ww = np.array(w, float)
    avail = comp.notna().values * ww
    df["score"] = (comp.fillna(0).values * ww).sum(1) / np.where(avail.sum(1) == 0, np.nan, avail.sum(1))
    df["n_components"] = comp.notna().sum(1)
    df = df[df.n_components >= 2]  # need at least two components
    return df.join(snap[["region"]]).sort_values("score", ascending=False)


top_rows, stab_rows = [], []
for sec in SECTORS:
    sc = score_table(2025, sec)
    sc["rank"] = np.arange(1, len(sc) + 1)
    sc["sector"] = sec
    top_rows.append(sc.reset_index())
    # sensitivity to weights: 1000 random weight vectors
    base_top = set(sc.index[:10])
    cnt = pd.Series(0, index=sc.index)
    jac = []
    for _ in range(1000):
        w = RNG.dirichlet(np.ones(3))
        s2 = score_table(2025, sec, tuple(w))
        tp = set(s2.index[:10])
        cnt[list(tp & set(cnt.index))] += 1
        jac.append(len(tp & base_top) / len(tp | base_top))
    stab_rows.append(dict(sector=sec, mean_jaccard_top10=np.mean(jac), min_jaccard_top10=np.min(jac), n_candidates=len(sc)))
    sc["top10_freq"] = cnt / 1000
    top_rows[-1] = sc.reset_index()
allsc = pd.concat(top_rows)
allsc.to_csv("results/recommender_scores_2025.csv", index=False)
pd.DataFrame(stab_rows).to_csv("results/recommender_weight_sensitivity.csv", index=False)

# --- backtest: predict 2020->2025 growth of sector employment from information available in 2020
bt_rows = []
for sec in SECTORS:
    sh, n = "sh_" + SHORT[sec], "n_" + SHORT[sec]
    s20 = score_table(2020, sec, base_year=2016)
    target = growth(n, 2020, 2025)
    j = s20.join(target.rename("future_growth"), how="inner").dropna(subset=["future_growth"])
    if len(j) < 20:
        continue
    k10 = 10
    actual_top = set(j.future_growth.nlargest(k10).index)
    for name, col in [("Baseline A: largest employment", "n"), ("Baseline B: highest share", "share"),
                      ("Past growth only", "growth"), ("Composite score", "score")]:
        jj = j.dropna(subset=[col])
        pred_top = set(jj[col].nlargest(k10).index)
        rho = spearmanr(jj[col], jj.future_growth).statistic
        # permutation p-value for Spearman (shuffle target)
        perm = [spearmanr(jj[col], RNG.permutation(jj.future_growth.values)).statistic for _ in range(1000)]
        p = (np.sum(np.abs(perm) >= abs(rho)) + 1) / 1001
        bt_rows.append(dict(sector=sec, method=name, n=len(jj), spearman=rho, perm_p=p,
                            precision_at_10=len(pred_top & actual_top) / k10,
                            random_expected_p10=k10 / len(jj)))
bt = pd.DataFrame(bt_rows)
bt.to_csv("results/recommender_backtest.csv", index=False)

# --- figure 3: top-10 per sector with stability
fig, axes = plt.subplots(1, 3, figsize=(16, 5.2))
for ax, sec in zip(axes, SECTORS):
    sc = allsc[allsc.sector == sec].head(10).iloc[::-1]
    lab = [f"{r.geo_key.split(' | ')[1].replace(' район', '').replace('район ', '')} ({r.region[:10]})" for r in sc.itertuples()]
    ax.barh(lab, sc.score, color="#2166AC")
    for i, r in enumerate(sc.itertuples()):
        ax.text(r.score, i, f" {r.top10_freq:.0%}", va="center", fontsize=8, color="#444")
    ax.set_title(sec + " - top 10 districts, 2025", fontsize=10)
    ax.set_xlabel("Composite score (z-units)")
    ax.tick_params(axis="y", labelsize=8)
fig.suptitle("Label at bar end = share of 1000 random weightings in which the district stays in the top 10", fontsize=9)
fig.tight_layout(rect=(0, 0, 1, 0.95))
fig.savefig("figures/C3_recommender_top10.png", dpi=200)
plt.close(fig)

# --- figure 4: backtest
fig, ax = plt.subplots(figsize=(9, 4.2))
pv = bt.pivot(index="method", columns="sector", values="spearman")
pv.plot.barh(ax=ax, color=["#1B9E77", "#D95F02", "#7570B3"])
ax.axvline(0, color="k", lw=0.8)
ax.set_xlabel("Spearman correlation: score in 2020 vs actual 2020-2025 employment growth")
ax.set_ylabel("")
ax.set_title("Backtest: does the score beat simple baselines?", fontsize=10)
fig.tight_layout()
fig.savefig("figures/C4_backtest.png", dpi=200)
plt.close(fig)

with open("results/summary.json", "w", encoding="utf-8") as f:
    json.dump(SUMMARY, f, ensure_ascii=False, indent=2, default=float)
print(json.dumps(SUMMARY, ensure_ascii=False, indent=2, default=float))
print(moran.round(4).to_string())
print(pd.DataFrame(res_rows).round(4))
print(prof.round(1))
print(pd.DataFrame(stab_rows).round(3))
print(bt.round(3).to_string())
