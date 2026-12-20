# 🌡️ Urban Heat Island Analyzer

Interactive Streamlit app: type a city name and get a map of land-surface temperature,
vegetation and built-up indices on a regular grid, plus statistically significant hot spots.

**Pipeline**

1. City name → boundary polygon from OpenStreetMap (Nominatim), or upload your own GeoJSON / zipped Shapefile.
2. Boundary → regular grid (250–1000 m) in the local UTM zone (GeoPandas / Shapely / NumPy).
3. Google Earth Engine → Landsat 8/9 LST (°C), Sentinel-2 NDVI and NDBI, cloud-masked median composite,
   averaged per cell with `reduceRegions`.
4. pandas / NumPy → z-scores, correlations, least-squares fit (LST vs NDVI / NDBI),
   built-up vs green ΔT, and **Getis-Ord Gi\*** hot/cold spots.
5. Output: interactive map, charts, CSV and GeoJSON download.

## Run

```bash
python -m venv venv
venv\Scripts\activate          # Windows
pip install -r requirements.txt
earthengine authenticate       # once
set EE_PROJECT=your-cloud-project-id
streamlit run app.py
```

## Tests

```bash
pip install pytest
pytest
```

Earth Engine is mocked in the tests, so they run offline.

## Notes

- Best results: summer date range, cell size ≥ 500 m for large cities.
- LST here is a seasonal median, not a single-date value; cells with no valid pixels (water, clouds) are dropped.
- Map tiles and boundaries © OpenStreetMap contributors.
