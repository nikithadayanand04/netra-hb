"""Dashboard features: village heatmap, before vs after treatment, and the care funnel.

Each feature has a data step (plain pandas, tested in tests/test_insights.py) and a drawing step (Plotly in Streamlit).
They take the same rows as the analytics page (Store.aggregates), so every filter on that page applies to them too."""
from __future__ import annotations

import hashlib
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

LOW = ("Mild anaemia", "Moderate anaemia", "Severe anaemia")
REFERRED = ("Referred", "Attended", "Closed")
TREATED = ("Clinician confirmed treatment required", "Treatment started", "Treatment completed")
LOCATIONS = Path(__file__).resolve().parent / "village_locations.csv"   # optional: area,lat,lon for exact pins

# Approximate state centres, used to place a village when no exact location is recorded.
STATE_CENTRES = {
    "andhra pradesh": (15.9, 79.7), "arunachal pradesh": (28.2, 94.7), "assam": (26.2, 92.9), "bihar": (25.6, 85.5),
    "chhattisgarh": (21.3, 81.9), "goa": (15.3, 74.1), "gujarat": (22.3, 71.6), "haryana": (29.1, 76.1),
    "himachal pradesh": (31.9, 77.2), "jharkhand": (23.6, 85.3), "karnataka": (14.5, 75.7), "kerala": (10.4, 76.4),
    "madhya pradesh": (23.5, 78.5), "maharashtra": (19.4, 76.1), "manipur": (24.7, 93.9), "meghalaya": (25.5, 91.3),
    "mizoram": (23.3, 92.8), "nagaland": (26.1, 94.5), "odisha": (20.5, 84.4), "punjab": (30.9, 75.4),
    "rajasthan": (26.6, 73.8), "sikkim": (27.6, 88.5), "tamil nadu": (11.0, 78.4), "telangana": (17.9, 79.0),
    "tripura": (23.8, 91.6), "uttar pradesh": (27.0, 80.9), "uttarakhand": (30.1, 79.2), "west bengal": (23.0, 87.9),
    "delhi": (28.6, 77.2), "jammu and kashmir": (33.6, 75.1), "ladakh": (34.2, 77.6), "puducherry": (11.9, 79.8),
}


def _completed(frame: pd.DataFrame) -> pd.DataFrame:
    return frame[(frame["status"] == "Completed") & (frame["classification"] != "Needs review")]


# ---------------------------------------------------------------- 1. village heatmap
def village_summary(frame: pd.DataFrame) -> pd.DataFrame:
    """Per village: people screened (completed, valid results), low-Hb count and share, severe count."""
    done = _completed(frame)
    if done.empty:
        return pd.DataFrame(columns=["area", "screened", "low_hb", "severe", "low_share"])
    g = done.groupby("area")
    out = pd.DataFrame({"screened": g.size(),
                        "low_hb": g["classification"].apply(lambda s: int(s.isin(LOW).sum())),
                        "severe": g["classification"].apply(lambda s: int((s == "Severe anaemia").sum()))})
    out["low_share"] = out["low_hb"] / out["screened"]
    return out.reset_index().sort_values("low_share", ascending=False, ignore_index=True)


def locate(areas: pd.Series) -> pd.DataFrame:
    """lat/lon per area: exact pins from village_locations.csv, else the state centre plus a small fixed offset."""
    exact = {}
    if LOCATIONS.exists():
        pins = pd.read_csv(LOCATIONS)
        exact = {r.area: (r.lat, r.lon) for r in pins.itertuples()}
    rows = []
    for area in areas:
        if area in exact:
            lat, lon = exact[area]
            how = "recorded"
        else:
            state = str(area).split(",")[0].strip().lower()
            if state not in STATE_CENTRES:
                rows.append({"area": area, "lat": None, "lon": None, "located": "unknown"})
                continue
            lat, lon = STATE_CENTRES[state]
            h = int(hashlib.md5(str(area).encode()).hexdigest()[:8], 16)
            lat, lon = lat + ((h % 100) - 50) / 120, lon + (((h // 100) % 100) - 50) / 120
            how = "approximate (state centre)"
        rows.append({"area": area, "lat": lat, "lon": lon, "located": how})
    return pd.DataFrame(rows)


def monthly_grid(frame: pd.DataFrame) -> pd.DataFrame:
    """Village x month share of valid results that are low Hb (NaN where nobody was screened)."""
    done = _completed(frame).copy()
    if done.empty:
        return pd.DataFrame()
    done["month"] = pd.to_datetime(done["event_day"]).dt.strftime("%Y-%m")
    done["low"] = done["classification"].isin(LOW)
    return done.pivot_table(index="area", columns="month", values="low", aggfunc="mean").sort_index()


def show_village_heatmap(frame: pd.DataFrame, key: str = "analytics") -> None:
    st.subheader("Village heatmap")
    summary = village_summary(frame)
    if summary.empty:
        st.info("No completed screenings in this selection.")
        return
    places = summary.merge(locate(summary["area"]), on="area")
    on_map = places.dropna(subset=["lat", "lon"])
    map_tab, grid_tab, table_tab = st.tabs(["Map", "Village × month", "Ranking"])
    with map_tab:
        if on_map.empty:
            st.caption("Add village pins in app/anaemia/village_locations.csv (area,lat,lon) to place your areas.")
        else:
            fig = px.scatter_geo(on_map, lat="lat", lon="lon", size="screened", color="low_share",
                                 color_continuous_scale=["#2b7868", "#f2d27a", "#d9822b", "#a8283c"],
                                 range_color=(0, max(0.6, float(on_map["low_share"].max()))),
                                 hover_name="area", size_max=38,
                                 hover_data={"screened": True, "low_hb": True, "severe": True,
                                             "low_share": ":.0%", "lat": False, "lon": False, "located": True},
                                 labels={"low_share": "Low Hb share", "screened": "Screened", "low_hb": "Low Hb",
                                         "severe": "Severe", "located": "Location"})
            fig.update_geos(scope="asia", lataxis_range=[6, 37], lonaxis_range=[67, 98], showcountries=True,
                            countrycolor="#9aa3b5", showland=True, landcolor="#f3f1ec", showocean=True,
                            oceancolor="#e3edf5", showsubunits=True, subunitcolor="#c9ced8")
            fig.update_layout(height=560, margin=dict(l=0, r=0, t=10, b=0),
                              coloraxis_colorbar=dict(title="Low Hb", tickformat=".0%"))
            st.plotly_chart(fig, key="hb-village-map-" + key, width="stretch")
            if (on_map["located"] != "recorded").any():
                st.caption("Bubble size = people screened, colour = share with low Hb. Villages without a recorded "
                           "location sit near their state centre. The base map needs an internet connection.")
    with grid_tab:
        grid = monthly_grid(frame)
        fig = px.imshow(grid, color_continuous_scale=["#2b7868", "#f2d27a", "#d9822b", "#a8283c"], zmin=0,
                        zmax=max(0.6, float(grid.max().max())), aspect="auto",
                        labels={"x": "Month", "y": "Village", "color": "Low Hb share"})
        fig.update_traces(hovertemplate="%{y}<br>%{x}: %{z:.0%} low Hb<extra></extra>")
        fig.update_layout(height=120 + 38 * len(grid), margin=dict(l=0, r=0, t=10, b=0),
                          coloraxis_colorbar=dict(tickformat=".0%"))
        st.plotly_chart(fig, key="hb-village-grid-" + key, width="stretch")
        st.caption("Each cell: share of that month's valid results in the village that were mild, moderate or severe. "
                   "Blank = nobody screened.")
    with table_tab:
        shown = summary.assign(low_share=(summary["low_share"] * 100).round(0).astype(int).astype(str) + "%")
        st.dataframe(shown.rename(columns={"area": "Village", "screened": "Screened", "low_hb": "Low Hb",
                                           "severe": "Severe", "low_share": "Low Hb share"}),
                     hide_index=True, width="stretch")
        worst = summary.iloc[0]
        st.caption(f"Highest share: {worst['area']} ({worst['low_share']:.0%} of {int(worst['screened'])} screened). "
                   "Shares describe people tested, not the whole village.")


# ---------------------------------------------------------------- 2. before vs after
def before_after(frame: pd.DataFrame) -> pd.DataFrame:
    """People with two or more measured completed results: first and latest Hb (g/dL) and the change."""
    done = frame[(frame["status"] == "Completed")].dropna(subset=["measured_gl"]).sort_values("event_day")
    if done.empty:
        return pd.DataFrame(columns=["person_id", "first_day", "first_hb", "latest_day", "latest_hb", "change",
                                     "first_class", "latest_class", "outcome"])
    g = done.groupby("person_id")
    out = pd.DataFrame({"tests": g.size(), "first_day": g["event_day"].first(), "latest_day": g["event_day"].last(),
                        "first_hb": g["measured_gl"].first() / 10, "latest_hb": g["measured_gl"].last() / 10,
                        "first_class": g["classification"].first(), "latest_class": g["classification"].last(),
                        "area": g["area"].last()})
    out = out[out["tests"] >= 2].reset_index()
    out["change"] = (out["latest_hb"] - out["first_hb"]).round(1)
    out["outcome"] = pd.cut(out["change"], [-99, -0.5, 0.5, 99], labels=["Lower", "About the same", "Improved"])
    return out


def show_before_after(frame: pd.DataFrame, key: str = "analytics") -> None:
    st.subheader("Before vs after: people tested more than once")
    pairs = before_after(frame)
    if pairs.empty:
        st.info("Nobody in this selection has two measured Hb results yet. Re-test after treatment to see change here.")
        return
    counts = pairs["outcome"].value_counts()
    cols = st.columns(4)
    cols[0].metric("People re-tested", len(pairs), border=True)
    cols[1].metric("Improved (≥ 0.5 g/dL)", int(counts.get("Improved", 0)), border=True)
    cols[2].metric("About the same", int(counts.get("About the same", 0)), border=True)
    cols[3].metric("Average change", f"{pairs['change'].mean():+.1f} g/dL", border=True)
    colour = {"Improved": "#2b7868", "About the same": "#8a93a6", "Lower": "#a8283c"}
    fig = go.Figure()
    for outcome, c in colour.items():
        part = pairs[pairs["outcome"] == outcome]
        for i, r in enumerate(part.itertuples()):
            fig.add_trace(go.Scatter(
                x=["First test", "Latest test"], y=[r.first_hb, r.latest_hb], mode="lines+markers",
                line=dict(color=c, width=2), marker=dict(size=8), name=outcome, legendgroup=outcome,
                showlegend=i == 0, opacity=0.75,
                hovertemplate=(f"{r.area}<br>{r.first_day}: {r.first_hb:.1f} → {r.latest_day}: {r.latest_hb:.1f} g/dL"
                               f"<br>{r.first_class} → {r.latest_class}<extra></extra>")))
    for name, y in (("Child 6–59 m cut-off 11", 11.0), ("Women cut-off 12", 12.0)):
        fig.add_hline(y=y, line_dash="dot", line_color="#9aa3b5", annotation_text=name, annotation_position="right")
    fig.update_layout(height=460, yaxis_title="Hb (g/dL)", margin=dict(l=0, r=0, t=10, b=0),
                      legend=dict(orientation="h", y=1.08))
    left, right = st.columns([1.6, 1])
    with left:
        st.plotly_chart(fig, key="hb-before-after-" + key, width="stretch")
    with right:
        moved = pd.crosstab(pairs["first_class"], pairs["latest_class"])
        st.caption("Result category, first test (rows) → latest test (columns)")
        st.dataframe(moved, width="stretch")
    st.caption("Each line is one person's first and latest measured blood Hb. Change after treatment also depends on "
               "time between tests and adherence; this chart shows what was measured, not why.")


# ---------------------------------------------------------------- 3. care funnel
def care_funnel(frame: pd.DataFrame) -> pd.DataFrame:
    """Unique people at each step from screening to completed follow-up (latest record per person)."""
    done = frame[frame["status"] == "Completed"].sort_values("event_day")
    if done.empty:
        return pd.DataFrame(columns=["step", "people"])
    latest = done.groupby("person_id").last()
    # each step keeps only the people who also passed every earlier step, so the funnel can only narrow
    masks = [("Screened", pd.Series(True, index=latest.index)),
             ("Low Hb found", latest["classification"].isin(LOW)),
             ("Referred", latest["referral_status"].isin(REFERRED)),
             ("Treatment documented", latest["treatment_status"].isin(TREATED)),
             ("Seen at health centre", latest["referral_status"].isin(("Attended", "Closed"))),
             ("Follow-up completed", latest["follow_status"] == "Completed")]
    keep, steps = pd.Series(True, index=latest.index), []
    for name, m in masks:
        keep &= m.fillna(False).astype(bool)
        steps.append((name, int(keep.sum())))
    out = pd.DataFrame(steps, columns=["step", "people"])
    out["of_previous"] = (out["people"] / out["people"].shift(1)).fillna(1.0)
    return out


def show_care_funnel(frame: pd.DataFrame, key: str = "analytics") -> None:
    st.subheader("Care funnel: from screening to follow-up")
    funnel = care_funnel(frame)
    if funnel.empty or funnel["people"].iloc[0] == 0:
        st.info("No completed screenings in this selection.")
        return
    fig = go.Figure(go.Funnel(
        y=funnel["step"], x=funnel["people"], textinfo="value+percent previous",
        marker=dict(color=["#3274a3", "#b84d57", "#dea252", "#8b7daa", "#187767", "#2b7868"]),
        connector=dict(line=dict(color="#c9ced8", width=1))))
    fig.update_layout(height=420, margin=dict(l=0, r=0, t=10, b=0))
    st.plotly_chart(fig, key="hb-care-funnel-" + key, width="stretch")
    drops = funnel.iloc[2:][funnel["of_previous"].iloc[2:] < 1]
    if len(drops):
        worst = drops.loc[drops["of_previous"].idxmin()]
        prev = funnel["step"].iloc[funnel.index.get_loc(worst.name) - 1]
        st.caption(f"Biggest drop: {prev} → {worst['step']} ({1 - worst['of_previous']:.0%} lost). "
                   "That is the step to focus follow-up visits on. Each person is counted once, on their latest result.")
