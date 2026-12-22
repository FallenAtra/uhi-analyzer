# 🌡️ Urban Heat Island Analyzer

**🔗 Live demo: https://uhi-analyzer-local2.streamlit.app**

An interactive web app that maps the **urban heat island (UHI)** effect for any city.
Type a city name (or upload a boundary) and the app builds a grid over the city, pulls
**Landsat 8/9 land-surface temperature** and **Sentinel-2 NDVI / NDBI** from Google Earth Engine,
and finds **statistically significant hot and cold spots**.

![Hot spot map](images/hotspots.png)

## Features

- 🔎 City search via OpenStreetMap, or upload your own boundary (GeoJSON / zipped Shapefile)
- 🧱 Regular analysis grid (250–1000 m) in the local UTM zone
- 🛰️ Landsat 8/9 LST (°C), Sentinel-2 NDVI and NDBI, cloud-masked median composite for your date range
- 📊 Correlations, least-squares fit of LST vs NDVI / NDBI, built-up vs green ΔT
- 🔥 Getis-Ord **Gi\*** hot / cold spot detection (95 % and 99 % confidence)
- 🗺️ Interactive map with switchable layers, plus CSV and GeoJSON export

| Map layers | Statistics |
|---|---|
| ![LST](images/lst.png) | ![Stats](images/stats.png) |

## How it works

1. **Boundary** – the city name is geocoded with OpenStreetMap Nominatim and the polygon boundary is used.
2. **Grid** – the boundary is reprojected to its UTM zone and covered with square cells
   (cells covered less than 50 % by the city are dropped).
3. **Earth Engine** – for the chosen dates:
   - LST = `ST_B10 × 0.00341802 + 149.0 − 273.15` (°C), Landsat Collection 2 Level-2, cloud and shadow masked
   - NDVI = (NIR − Red) / (NIR + Red) = (B8 − B4) / (B8 + B4)
   - NDBI = (SWIR1 − NIR) / (SWIR1 + NIR) = (B11 − B8) / (B11 + B8)
   - median composite, then the mean per cell (`reduceRegions`, 30 m)
4. **Analysis (pandas / NumPy)** – z-scores, Pearson correlations, linear fit, built-up vs green ΔT
   (top-quartile NDBI cells minus top-quartile NDVI cells), and **Gi\*** with queen-contiguity neighbours.
5. **Output** – map, charts, tables and downloads.

### What is Gi\*?

Getis-Ord Gi\* compares each cell and its 8 neighbours with the city-wide average.
A high positive z-score (> 1.96 → 95 %, > 2.58 → 99 %) means a *cluster* of unusually hot cells,
not just one hot pixel; negative scores mark cold clusters.

## Run locally

```bash
git clone https://github.com/FallenAtra/uhi-analyzer.git
cd uhi-analyzer
python -m venv venv
venv\Scripts\activate          # Windows (Linux/macOS: source venv/bin/activate)
pip install -r requirements.txt
earthengine authenticate       # once
set EE_PROJECT=your-cloud-project-id    # Linux/macOS: export EE_PROJECT=...
streamlit run app.py
```

You need a Google Earth Engine account (free for non-commercial use) and a Cloud project registered for it.

## Deploy (Streamlit Community Cloud)

1. Push the repo to GitHub and create the app at <https://share.streamlit.io>.
2. In **Settings → Secrets**, add a Google service-account key (never commit it):

   ```toml
   [gee_service_account]
   type = "service_account"
   project_id = "..."
   private_key_id = "..."
   private_key = "-----BEGIN PRIVATE KEY-----\n...\n-----END PRIVATE KEY-----\n"
   client_email = "...@....iam.gserviceaccount.com"
   client_id = "..."
   token_uri = "https://oauth2.googleapis.com/token"
   ```

3. Register the service account for Earth Engine, and in **Settings → Sharing** choose
   *"This app is public and searchable"* so anyone with the link can open it.

## Tests

```bash
pip install pytest
pytest
```

Earth Engine and OpenStreetMap calls are mocked, so the test suite runs offline.
It covers grid generation, Gi\* on planted hot spots, correlations, authentication handling and a full app run.

## Limitations

- LST is a **seasonal median**, not a single-date value; use a summer range for the clearest heat signal.
- Cells with no valid pixels (water, persistent cloud) are dropped.
- Landsat thermal pixels are 100 m resampled to 30 m, so cells smaller than ~250 m add little information.
- The free server has limited memory: for large cities use cells of 500 m or more.
- LST is surface temperature, not air temperature.

## Project structure

```
app.py          Streamlit interface
uhi/geo.py      geocoding and grid generation
uhi/gee.py      Earth Engine composite and zonal statistics
uhi/analysis.py statistics (pandas / NumPy), Gi*
uhi/viz.py      Folium maps
tests/          pytest suite
```

## Data and credits

Landsat 8/9 Collection 2 (USGS/NASA), Sentinel-2 SR (ESA / Copernicus), processed with Google Earth Engine.
Boundaries and map tiles © OpenStreetMap contributors.

## License

MIT