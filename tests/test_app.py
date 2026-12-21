import io
import zipfile

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely.geometry import box
import streamlit as st
from streamlit.testing.v1 import AppTest

from uhi import gee, geo


def fake_zonal(grid, start, end, scale=30):
    rng = np.random.default_rng(0)
    df = grid[["cell_id", "row", "col", "area_km2"]].copy()
    ndvi = rng.uniform(0.1, 0.8, len(df))
    df["NDVI"] = ndvi
    df["NDBI"] = -ndvi + rng.normal(0, 0.05, len(df))
    df["LST"] = 45 - 15 * ndvi + rng.normal(0, 0.5, len(df))
    return df


def test_app_end_to_end(monkeypatch):
    st.cache_data.clear()
    place = geo.Place("Fake City", box(53.0, 36.55, 53.05, 36.60))
    monkeypatch.setattr(geo, "search_places", lambda q, **k: [place])
    monkeypatch.setattr(gee, "init", lambda project=None, service_account_info=None: None)
    monkeypatch.setattr(gee, "zonal_means", fake_zonal)

    at = AppTest.from_file("../app.py", default_timeout=60).run()
    assert not at.exception
    at.button[0].click().run()
    assert not at.exception, at.exception
    assert not at.error, [e.value for e in at.error]
    assert any("Fake City" in s.value for s in at.subheader)
    assert len(at.tabs) == 3


def test_app_reports_missing_city(monkeypatch):
    st.cache_data.clear()
    def boom(q, **k):
        raise geo.CityNotFound("nothing here")
    monkeypatch.setattr(geo, "search_places", boom)
    at = AppTest.from_file("../app.py", default_timeout=60).run()
    at.button[0].click().run()
    assert [e.value for e in at.error] == ["nothing here"]


def test_zipped_shapefile_readable(tmp_path):
    gdf = gpd.GeoDataFrame({"a": [1]}, geometry=[box(53, 36.5, 53.05, 36.55)], crs=4326)
    gdf.to_file(tmp_path / "b.shp")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for f in tmp_path.iterdir():
            z.write(f, f.name)
    buf.seek(0)
    place = geo.load_boundary(gpd.read_file(buf))
    assert place.geometry.geom_type == "Polygon"
