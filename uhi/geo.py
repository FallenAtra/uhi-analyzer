"""Geocoding a city name and building a regular analysis grid over it."""
from __future__ import annotations

from dataclasses import dataclass

import geopandas as gpd
import numpy as np
import requests
import shapely
from shapely.geometry import shape
from shapely.geometry.base import BaseGeometry

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "uhi-analyzer/0.1 (student remote-sensing project)"


class CityNotFound(Exception):
    """No polygon boundary could be found for the requested place."""


class GridTooLarge(Exception):
    """The requested grid would contain too many cells."""


@dataclass
class Place:
    name: str
    geometry: BaseGeometry  # polygon / multipolygon in EPSG:4326


def search_places(query: str, limit: int = 8, session=requests) -> list[Place]:
    """Look up `query` on OpenStreetMap (Nominatim) and return places that have a polygon boundary."""
    query = query.strip()
    if not query:
        raise CityNotFound("Empty place name.")
    resp = session.get(
        NOMINATIM_URL,
        params={"q": query, "format": "jsonv2", "polygon_geojson": 1, "limit": limit},
        headers={"User-Agent": USER_AGENT, "Accept-Language": "en"},
        timeout=30,
    )
    resp.raise_for_status()
    try:
        items = resp.json()
    except ValueError as exc:
        raise CityNotFound(
            f"OpenStreetMap returned a non-JSON reply (status {resp.status_code}): {resp.text[:300]!r}. "
            "Try again later or upload a boundary file."
        ) from exc
    places = []
    for item in items:
        geojson = item.get("geojson") or {}
        if geojson.get("type") not in ("Polygon", "MultiPolygon"):
            continue
        geom = shape(geojson)
        if not geom.is_valid:
            geom = shapely.make_valid(geom)
        places.append(Place(name=item.get("display_name", query), geometry=geom))
    if not places:
        raise CityNotFound(
            f"No polygon boundary found for '{query}'. Try a more specific name "
            "(e.g. 'Sari, Mazandaran, Iran') or upload a boundary file."
        )
    return places


def load_boundary(gdf: gpd.GeoDataFrame) -> Place:
    """Build a Place from an uploaded GeoDataFrame (all features are dissolved into one boundary)."""
    if gdf.empty:
        raise CityNotFound("The uploaded file has no features.")
    if gdf.crs is None:
        gdf = gdf.set_crs(4326)
    gdf = gdf.to_crs(4326)
    geom = gdf.geometry.union_all()
    if geom.geom_type not in ("Polygon", "MultiPolygon"):
        raise CityNotFound("The uploaded file must contain polygons.")
    return Place(name="Uploaded boundary", geometry=geom)


def make_grid(
    boundary: BaseGeometry,
    cell_m: float = 500.0,
    min_coverage: float = 0.5,
    max_cells: int = 5000,
) -> gpd.GeoDataFrame:
    """Regular square grid (in the local UTM zone) clipped to `boundary` (EPSG:4326 in and out).

    Cells covered less than `min_coverage` by the boundary are dropped. Each cell gets
    `cell_id`, `row`, `col` (grid position, used for neighbours) and `area_km2`.
    """
    if cell_m <= 0:
        raise ValueError("cell_m must be positive")
    bnd = gpd.GeoSeries([boundary], crs=4326)
    utm = bnd.estimate_utm_crs()
    poly = bnd.to_crs(utm).iloc[0]

    minx, miny, maxx, maxy = poly.bounds
    n_cols = int(np.ceil((maxx - minx) / cell_m))
    n_rows = int(np.ceil((maxy - miny) / cell_m))
    if n_cols * n_rows > max_cells * 40:  # cheap guard before allocating huge arrays
        raise GridTooLarge("Area is far too large for this cell size; increase the cell size.")

    cols, rows = np.meshgrid(np.arange(n_cols), np.arange(n_rows))
    cols, rows = cols.ravel(), rows.ravel()
    x0 = minx + cols * cell_m
    y0 = miny + rows * cell_m
    cells = shapely.box(x0, y0, x0 + cell_m, y0 + cell_m)

    prepared = gpd.GeoSeries(cells, crs=utm)
    hit = prepared.intersects(poly).to_numpy()
    cells, rows, cols = cells[hit], rows[hit], cols[hit]

    inter = shapely.intersection(cells, poly)
    coverage = shapely.area(inter) / (cell_m * cell_m)
    keep = coverage >= min_coverage
    if keep.sum() > max_cells:
        raise GridTooLarge(
            f"{int(keep.sum())} cells requested (limit {max_cells}). Increase the cell size."
        )
    if keep.sum() == 0:
        raise CityNotFound("The boundary is too small for this cell size.")

    grid = gpd.GeoDataFrame(
        {
            "row": rows[keep],
            "col": cols[keep],
            "area_km2": shapely.area(inter[keep]) / 1e6,
        },
        geometry=inter[keep],
        crs=utm,
    ).to_crs(4326)
    grid.insert(0, "cell_id", np.arange(len(grid)))
    return grid.reset_index(drop=True)
