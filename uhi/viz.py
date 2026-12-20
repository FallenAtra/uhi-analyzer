"""Folium map helpers (no Streamlit dependency, so they are easy to test)."""
from __future__ import annotations

import branca.colormap as cm
import folium
import geopandas as gpd

HOTSPOT_COLORS = {
    "Hot spot 99%": "#b2182b",
    "Hot spot 95%": "#ef8a62",
    "Not significant": "#f0f0f0",
    "Cold spot 95%": "#67a9cf",
    "Cold spot 99%": "#2166ac",
}

PALETTES = {
    "LST": ["#313695", "#74add1", "#ffffbf", "#f46d43", "#a50026"],
    "NDVI": ["#8c510a", "#f6e8c3", "#c7eae5", "#35978f", "#01665e"],
    "NDBI": ["#2166ac", "#d1e5f0", "#f7f7f7", "#fddbc7", "#b2182b"],
}


def make_map(gdf: gpd.GeoDataFrame, column: str) -> folium.Map:
    """Choropleth of `column` (LST / NDVI / NDBI continuous, or `hotspot` categorical)."""
    minx, miny, maxx, maxy = gdf.total_bounds
    m = folium.Map(tiles="OpenStreetMap", control_scale=True)
    m.fit_bounds([[miny, minx], [maxy, maxx]])

    if column == "hotspot":
        def color(row):
            return HOTSPOT_COLORS.get(row["hotspot"], "#f0f0f0")
        legend = None
    else:
        vmin, vmax = float(gdf[column].min()), float(gdf[column].max())
        if vmin == vmax:
            vmax = vmin + 1e-9
        legend = cm.LinearColormap(PALETTES[column], vmin=vmin, vmax=vmax, caption=column)

        def color(row):
            return legend(row[column])

    tooltip_cols = [c for c in ["cell_id", "LST", "NDVI", "NDBI", "hotspot"] if c in gdf.columns]
    data = gdf[[*tooltip_cols, "geometry"]].copy()
    data["_color"] = [color(r) for _, r in gdf.iterrows()]
    for c in ("LST", "NDVI", "NDBI"):
        if c in data:
            data[c] = data[c].round(3)

    folium.GeoJson(
        data.to_json(),
        style_function=lambda f: {
            "fillColor": f["properties"]["_color"],
            "color": "#555",
            "weight": 0.3,
            "fillOpacity": 0.75,
        },
        tooltip=folium.GeoJsonTooltip(fields=tooltip_cols),
    ).add_to(m)
    if legend is not None:
        legend.add_to(m)
    return m
