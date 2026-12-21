"""Earth Engine side: build the LST / NDVI / NDBI composite and average it over each grid cell."""
from __future__ import annotations

import json
import os

import ee
import geopandas as gpd
import pandas as pd
from google.oauth2 import service_account
from shapely.geometry import mapping

BANDS = ["LST", "NDVI", "NDBI"]
CHUNK = 500  # features per reduceRegions call


class EarthEngineNotReady(Exception):
    """Earth Engine could not be initialised (not authenticated / wrong project)."""


def normalize_service_account(info: dict | str) -> dict:
    """Accept the key as dict or JSON string and repair a private_key whose newlines are escaped."""
    if isinstance(info, str):
        try:
            info = json.loads(info)
        except ValueError as exc:
            raise EarthEngineNotReady("The service-account secret is not valid JSON/TOML.") from exc
    info = dict(info)
    missing = [k for k in ("client_email", "private_key") if not info.get(k)]
    if missing:
        raise EarthEngineNotReady(f"The service-account secret is missing: {', '.join(missing)}.")
    info["private_key"] = info["private_key"].replace("\\n", "\n")
    return info


def init(project: str | None = None, service_account_info: dict | str | None = None) -> None:
    """Initialise Earth Engine.

    With `service_account_info` (the parsed JSON key) it authenticates non-interactively
    (for servers); otherwise it uses the credentials saved by `earthengine authenticate`.
    """
    info = normalize_service_account(service_account_info) if service_account_info else None
    project = project or (info or {}).get("project_id") or os.getenv("EE_PROJECT")
    try:
        if info:
            creds = service_account.Credentials.from_service_account_info(info, scopes=ee.oauth.SCOPES)
            ee.Initialize(creds, project=project)
        elif project:
            ee.Initialize(project=project)
        else:
            ee.Initialize()
    except Exception as exc:  # noqa: BLE001 - surfaced to the UI
        raise EarthEngineNotReady(
            "Earth Engine is not ready. Locally run `earthengine authenticate` and set your "
            "Cloud project id (EE_PROJECT); on a server provide a valid service account in the "
            f"app secrets. Details: {type(exc).__name__}: {exc}"
        ) from exc


def _landsat_lst(aoi: ee.Geometry, start: str, end: str) -> ee.Image:
    def prep(img):
        qa = img.select("QA_PIXEL")
        clear = qa.bitwiseAnd(1 << 3).eq(0).And(qa.bitwiseAnd(1 << 4).eq(0))  # cloud, shadow
        lst = img.select("ST_B10").multiply(0.00341802).add(149.0).subtract(273.15)
        return lst.rename("LST").updateMask(clear)

    col = (
        ee.ImageCollection("LANDSAT/LC08/C02/T1_L2")
        .merge(ee.ImageCollection("LANDSAT/LC09/C02/T1_L2"))
        .filterBounds(aoi)
        .filterDate(start, end)
        .map(prep)
    )
    return col.median()


def _sentinel_indices(aoi: ee.Geometry, start: str, end: str) -> ee.Image:
    def prep(img):
        scl = img.select("SCL")
        ok = scl.neq(3).And(scl.neq(8)).And(scl.neq(9)).And(scl.neq(10))  # shadow, clouds, cirrus
        img = img.updateMask(ok).divide(10000)
        ndvi = img.normalizedDifference(["B8", "B4"]).rename("NDVI")
        ndbi = img.normalizedDifference(["B11", "B8"]).rename("NDBI")
        return ndvi.addBands(ndbi)

    col = (
        ee.ImageCollection("COPERNICUS/S2_SR_HARMONIZED")
        .filterBounds(aoi)
        .filterDate(start, end)
        .filter(ee.Filter.lt("CLOUDY_PIXEL_PERCENTAGE", 30))
        .map(prep)
    )
    return col.median()


def build_composite(aoi: ee.Geometry, start: str, end: str) -> ee.Image:
    """Median composite with bands LST (deg C), NDVI, NDBI for [start, end)."""
    return _landsat_lst(aoi, start, end).addBands(_sentinel_indices(aoi, start, end)).select(BANDS)


def parse_result(features: list[dict]) -> pd.DataFrame:
    """Turn the `features` list returned by getInfo() into a DataFrame (cell_id + BANDS)."""
    rows = []
    for f in features:
        props = f.get("properties", {})
        rows.append({"cell_id": props["cell_id"], **{b: props.get(b) for b in BANDS}})
    df = pd.DataFrame(rows, columns=["cell_id", *BANDS])
    df[BANDS] = df[BANDS].apply(pd.to_numeric, errors="coerce")
    return df


def zonal_means(grid: gpd.GeoDataFrame, start: str, end: str, scale: int = 30) -> pd.DataFrame:
    """Mean LST / NDVI / NDBI per grid cell (merged back onto the grid's row/col columns)."""
    minx, miny, maxx, maxy = grid.total_bounds
    aoi = ee.Geometry.Rectangle([minx, miny, maxx, maxy])
    image = build_composite(aoi, start, end)

    frames = []
    for i in range(0, len(grid), CHUNK):
        part = grid.iloc[i : i + CHUNK]
        feats = [
            ee.Feature(ee.Geometry(mapping(geom)), {"cell_id": int(cid)})
            for cid, geom in zip(part["cell_id"], part.geometry)
        ]
        res = image.reduceRegions(
            collection=ee.FeatureCollection(feats), reducer=ee.Reducer.mean(), scale=scale
        )
        frames.append(parse_result(res.getInfo()["features"]))
    values = pd.concat(frames, ignore_index=True)
    return grid[["cell_id", "row", "col", "area_km2"]].merge(values, on="cell_id", how="left")
