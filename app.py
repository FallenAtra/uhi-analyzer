"""Streamlit app: Urban Heat Island analyzer.  Run with:  streamlit run app.py"""
from __future__ import annotations

import datetime as dt
import os

import geopandas as gpd
import pandas as pd
import streamlit as st
from streamlit_folium import st_folium

from uhi import analysis, geo, gee, viz

st.set_page_config(page_title="UHI Analyzer", page_icon="🌡️", layout="wide")
st.title("🌡️ Urban Heat Island Analyzer")
st.caption(
    "Type a city → the app builds a grid, pulls Landsat 8/9 land-surface temperature and "
    "Sentinel-2 NDVI/NDBI from Google Earth Engine, and finds statistically significant hot spots."
)


def _service_account() -> dict | str | None:
    """Service-account key from Streamlit secrets (only present when deployed)."""
    try:
        if "gee_service_account" in st.secrets:
            value = st.secrets["gee_service_account"]
            return value if isinstance(value, str) else dict(value)
    except Exception:  # noqa: BLE001 - no secrets file locally
        pass
    return None


@st.cache_data(show_spinner=False)
def cached_search(query: str):
    return geo.search_places(query)


@st.cache_data(show_spinner=False)
def cached_zonal(_grid: gpd.GeoDataFrame, key: str, start: str, end: str, project: str):
    gee.init(project or None, service_account_info=_service_account())
    return gee.zonal_means(_grid, start, end)


with st.sidebar:
    st.header("Inputs")
    city = st.text_input("City name", value="Sari, Mazandaran, Iran")
    uploaded = st.file_uploader("…or upload a boundary (GeoJSON / zipped Shapefile)", type=["geojson", "json", "zip"])
    cell_m = st.select_slider("Grid cell size (m)", options=[250, 500, 750, 1000], value=500)
    today = dt.date.today()
    default_year = today.year if today.month > 9 else today.year - 1
    period = st.date_input(
        "Date range (summer works best)",
        value=(dt.date(default_year, 6, 1), dt.date(default_year, 9, 15)),
    )
    project = st.text_input("Earth Engine project id", value=os.getenv("EE_PROJECT", ""))
    run = st.button("Run analysis", type="primary", use_container_width=True)

if run:
    try:
        if len(period) != 2:
            st.error("Pick both a start and an end date.")
            st.stop()
        start, end = (d.isoformat() for d in period)

        if uploaded is not None:
            data = gpd.read_file(uploaded)
            place = geo.load_boundary(data)
        else:
            with st.spinner("Searching OpenStreetMap…"):
                places = cached_search(city)
            st.session_state["places"] = places
            place = places[0]

        with st.spinner("Building grid…"):
            grid = geo.make_grid(place.geometry, cell_m=cell_m)
        with st.spinner(f"Querying Earth Engine for {len(grid)} cells (can take a minute)…"):
            table = cached_zonal(grid, f"{place.name}-{cell_m}", start, end, project)

        table = analysis.clean(table)
        if len(table) < 10:
            st.error("Too few cells with valid data. Try a longer date range or a larger cell size.")
            st.stop()
        table = analysis.gi_star(analysis.add_zscore(table))
        result = grid[["cell_id", "geometry"]].merge(table, on="cell_id")
        st.session_state["result"] = {"name": place.name, "gdf": result, "period": (start, end), "cell_m": cell_m}
    except (geo.CityNotFound, geo.GridTooLarge, gee.EarthEngineNotReady) as exc:
        st.error(str(exc))
    except Exception as exc:  # noqa: BLE001
        st.error(f"Something went wrong: {exc}")
        st.exception(exc)

res = st.session_state.get("result")
if not res:
    st.info("Set the inputs in the sidebar and press **Run analysis**.")
    st.stop()

gdf: gpd.GeoDataFrame = res["gdf"]
df = pd.DataFrame(gdf.drop(columns="geometry"))
st.subheader(res["name"])
st.caption(f"{len(df)} cells of {res['cell_m']} m · {res['period'][0]} → {res['period'][1]}")

tab_map, tab_stats, tab_data = st.tabs(["Map", "Statistics", "Data & export"])

with tab_map:
    layer = st.radio("Layer", ["hotspot", "LST", "NDVI", "NDBI"], horizontal=True,
                     format_func=lambda c: {"hotspot": "Hot spots (Gi*)"}.get(c, c))
    st_folium(viz.make_map(gdf, layer), height=520, use_container_width=True, returned_objects=[])

with tab_stats:
    bg = analysis.builtup_vs_green(df)
    c1, c2, c3 = st.columns(3)
    c1.metric("Mean LST", f"{df['LST'].mean():.1f} °C")
    c2.metric("Built-up vs green ΔT", f"{bg['delta_t']:.1f} °C")
    c3.metric("Hot-spot cells", int(df["hotspot"].str.startswith("Hot").sum()))

    x_name = st.selectbox("Relate LST to", ["NDVI", "NDBI"])
    fit = analysis.linear_fit(df[x_name], df["LST"])
    st.write(f"LST = {fit['slope']:.2f} · {x_name} + {fit['intercept']:.2f}  (R² = {fit['r2']:.2f})")
    st.scatter_chart(df, x=x_name, y="LST", height=320)

    st.write("Correlation matrix")
    st.dataframe(analysis.correlations(df).round(2))
    st.write("Summary")
    st.dataframe(analysis.summary(df))

with tab_data:
    st.write("10 hottest cells")
    st.dataframe(analysis.hottest(df)[["cell_id", "LST", "NDVI", "NDBI", "hotspot"]])
    st.download_button("Download CSV", df.to_csv(index=False).encode(), "uhi_cells.csv", "text/csv")
    st.download_button("Download GeoJSON", gdf.to_json().encode(), "uhi_cells.geojson", "application/geo+json")
