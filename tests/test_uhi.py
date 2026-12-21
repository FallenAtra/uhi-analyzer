import numpy as np
import pandas as pd
import pytest
from shapely.geometry import box

from uhi import analysis, gee, geo, viz

# ~ 5 km x 5 km box near Sari (degrees)
BOUNDARY = box(53.00, 36.55, 53.05, 36.60)


def test_make_grid_basic():
    grid = geo.make_grid(BOUNDARY, cell_m=500)
    assert grid.crs.to_epsg() == 4326
    assert {"cell_id", "row", "col", "area_km2"} <= set(grid.columns)
    assert grid["cell_id"].is_unique
    assert 60 <= len(grid) <= 120
    assert (grid["area_km2"] <= 0.25 + 1e-6).all()
    assert grid.geometry.is_valid.all()


def test_make_grid_too_large_and_too_small():
    with pytest.raises(geo.GridTooLarge):
        geo.make_grid(BOUNDARY, cell_m=100, max_cells=100)
    with pytest.raises(geo.CityNotFound):
        geo.make_grid(box(53.0, 36.55, 53.0005, 36.5505), cell_m=1000)


def test_search_places_filters_points(monkeypatch):
    class Resp:
        def raise_for_status(self): pass
        def json(self):
            return [
                {"display_name": "A point", "geojson": {"type": "Point", "coordinates": [0, 0]}},
                {"display_name": "A city", "geojson": box(0, 0, 1, 1).__geo_interface__},
            ]

    class Sess:
        def get(self, *a, **k): return Resp()

    places = geo.search_places("x", session=Sess())
    assert [p.name for p in places] == ["A city"]


def test_search_places_not_found():
    class Resp:
        def raise_for_status(self): pass
        def json(self): return []

    class Sess:
        def get(self, *a, **k): return Resp()

    with pytest.raises(geo.CityNotFound):
        geo.search_places("nowhere", session=Sess())


def _synthetic(n=20, seed=0):
    rng = np.random.default_rng(seed)
    rows, cols = np.meshgrid(np.arange(n), np.arange(n))
    df = pd.DataFrame({"cell_id": np.arange(n * n), "row": rows.ravel(), "col": cols.ravel()})
    df["NDVI"] = rng.uniform(0.1, 0.8, len(df))
    df["NDBI"] = -df["NDVI"] + rng.normal(0, 0.05, len(df))
    df["LST"] = 45 - 15 * df["NDVI"] + rng.normal(0, 0.5, len(df))
    return df


def test_correlations_and_fit():
    df = _synthetic()
    corr = analysis.correlations(df)
    assert corr.loc["LST", "NDVI"] < -0.9
    assert corr.loc["LST", "NDBI"] > 0.9
    fit = analysis.linear_fit(df["NDVI"], df["LST"])
    assert fit["slope"] == pytest.approx(-15, abs=1.0)
    assert fit["r2"] > 0.95


def test_builtup_vs_green_positive():
    assert analysis.builtup_vs_green(_synthetic())["delta_t"] > 3


def test_gi_star_finds_planted_hotspot():
    df = _synthetic()
    df["LST"] = 30.0 + np.random.default_rng(1).normal(0, 0.3, len(df))
    hot = (df["row"].between(4, 7)) & (df["col"].between(4, 7))
    cold = (df["row"].between(13, 16)) & (df["col"].between(13, 16))
    df.loc[hot, "LST"] += 6
    df.loc[cold, "LST"] -= 6
    out = analysis.gi_star(df)
    assert out.loc[hot, "hotspot"].str.startswith("Hot").mean() > 0.8
    assert out.loc[cold, "hotspot"].str.startswith("Cold").mean() > 0.8
    far = (df["row"] > 8) & (df["row"] < 12) & (df["col"] < 3)
    assert (out.loc[far, "hotspot"] == "Not significant").all()


def test_gi_star_constant_input_is_safe():
    df = _synthetic()
    df["LST"] = 30.0
    out = analysis.gi_star(df)
    assert (out["gi_z"] == 0).all()


def test_clean_drops_nan():
    df = _synthetic()
    df.loc[3, "LST"] = np.nan
    assert len(analysis.clean(df)) == len(df) - 1


def test_parse_result():
    feats = [
        {"properties": {"cell_id": 1, "LST": 40.2, "NDVI": 0.3, "NDBI": 0.1}},
        {"properties": {"cell_id": 2, "LST": None, "NDVI": 0.5}},
    ]
    df = gee.parse_result(feats)
    assert list(df.columns) == ["cell_id", "LST", "NDVI", "NDBI"]
    assert df["LST"].isna().tolist() == [False, True]
    assert df["NDBI"].isna().tolist() == [False, True]


def test_make_map_renders():
    grid = geo.make_grid(BOUNDARY, cell_m=1000)
    df = _synthetic(n=int(np.ceil(np.sqrt(len(grid)))))
    df = df.iloc[: len(grid)].copy()
    df["cell_id"] = grid["cell_id"].to_numpy()
    df = analysis.gi_star(df)
    gdf = grid[["cell_id", "geometry"]].merge(df, on="cell_id")
    for col in ("LST", "NDVI", "NDBI", "hotspot"):
        html = viz.make_map(gdf, col).get_root().render()
        assert "leaflet" in html.lower()


def _fake_key():
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    return {
        "type": "service_account", "project_id": "proj", "private_key_id": "k1",
        "private_key": pem, "client_email": "a@proj.iam.gserviceaccount.com",
        "client_id": "1", "token_uri": "https://oauth2.googleapis.com/token",
    }


@pytest.mark.parametrize("form", ["dict", "escaped_newlines", "json_string"])
def test_init_uses_service_account(monkeypatch, form):
    import json

    info = _fake_key()
    if form == "escaped_newlines":
        info["private_key"] = info["private_key"].replace("\n", "\\n")
    arg = json.dumps(info) if form == "json_string" else info
    seen = {}
    monkeypatch.setattr(gee.ee, "Initialize", lambda creds, project=None: seen.update(creds=creds, project=project))
    gee.init(None, service_account_info=arg)
    assert seen["project"] == "proj"
    assert seen["creds"].service_account_email == "a@proj.iam.gserviceaccount.com"


def test_service_account_missing_fields():
    with pytest.raises(gee.EarthEngineNotReady, match="missing"):
        gee.init("p", service_account_info={"project_id": "x"})


def test_init_failure_is_wrapped(monkeypatch):
    def boom(*a, **k): raise RuntimeError("no creds")
    monkeypatch.setattr(gee.ee, "Initialize", boom)
    with pytest.raises(gee.EarthEngineNotReady, match="RuntimeError"):
        gee.init("p")
