# NDVI Vegetation Stress Detection

A local FastAPI service for estimating possible vegetation stress from UAV NDVI GeoTIFF data. The application accepts a `.tif` or `.tiff` file with ready-to-use NDVI values in the first raster band, calculates vegetation statistics, generates several PNG visualizations, and returns JSON that can be rendered immediately by the built-in web interface.

## What the service does

- opens the main page at `http://127.0.0.1:8000`;
- accepts NDVI GeoTIFF files through `POST /api/analyze`;
- ignores `NaN`, `inf`, and `nodata` values;
- normalizes input NDVI to the working range `[-1, 1]` or `[0, 1]`, and converts data that looks like `uint8 0..255` into `[0, 1]`;
- builds a colored NDVI preview using a red-yellow-green scheme, where low NDVI is red, medium NDVI is yellow, high NDVI is green, and invalid or nodata pixels are dark gray;
- calculates median, p25, p10, vegetation coverage, and additional metrics for the filtered vegetation core;
- smooths edge artifacts so stress is not overestimated along vegetation patch boundaries;
- builds a stress class map and a separate problem-zone visualization;
- extracts density zones as smoothed spatial stress regions, calculates their area, severity, stress density, and NDVI statistics, and adds compact `cluster_debug` metadata for debugging;
- returns a final text assessment and an explanation of how it was calculated;
- lets the interface display three images, statistics tables, and a fullscreen result preview.

## Installing Pixi

Pixi is used to install Python dependencies and run the application. Install Pixi by following the official instructions: `https://pixi.sh/latest/installation/`.

After installation, check that the command is available:

```bash
pixi --version
```

## Installing dependencies and running the service

From the project root, install the environment:

```bash
pixi install
```

Start the local development server:

```bash
pixi run dev
```

Open the application in a browser:

```text
http://127.0.0.1:8000
```

## Docker

Build the image from the project root:

```bash
docker build -t ndvi-stress-detection .
```

Run the container:

```bash
docker run --rm -p 8000:8000 ndvi-stress-detection
```

If the expected `docker-compose.yml` is present in the project, the service can also be started with:

```bash
docker compose up --build
```

After startup, the application is available at `http://127.0.0.1:8000`.

## Supported formats

The service supports `.tif` and `.tiff` GeoTIFF files. The file must contain ready-to-use NDVI values in the first raster band.

The service expects NDVI values in the range `[-1, 1]` or `[0, 1]`. If the data looks like `uint8 0..255`, it is normalized to `[0, 1]`.

## What the interface shows

After analysis, the interface displays:

- a colored NDVI preview;
- a stress class map;
- a separate stress clusters map, where density zones are shown as filled translucent polygons with per-zone colors and labels such as `High #id`, `Medium #id`, `Low #id`, or `Mixed #id` over the NDVI preview;
- a `How the assessment was calculated` panel with the formula, a short explanation, and the current values;
- a legend with exact classification thresholds;
- a general statistics table;
- a class percentage table;
- a clusters table with ID, label, severity, area pixels, mean stress, mean density, high %, medium %, and low %;
- a fullscreen modal preview for result images.

The interface wording in this README describes the current T2 contract and expected behavior without depending on minor visual details. This keeps final synchronization with T3 simple if labels or layout are slightly refined.

## API

### `GET /`

Returns the HTML upload page.

### `POST /api/analyze`

Accepts an NDVI GeoTIFF file through multipart form data. The response keeps the existing keys `stats`, `class_percentages`, `assessment`, `images.ndvi_preview`, and `images.stress_map`, and adds fields for explanation and problem zones. Density zones are used only for visualization and zone metadata; they do not change `stats`, `class_percentages`, or `assessment`:

```json
{
  "stats": {
    "median_ndvi": 0.0,
    "p25_ndvi": 0.0,
    "p10_ndvi": 0.0,
    "vegetation_coverage": 0.0,
    "vegetation_core_coverage": 0.0,
    "removed_edge_pixels_percent": 0.0
  },
  "thresholds": {
    "vegetation_ndvi": 0.2,
    "normal_stress_lt": 0.1,
    "low_stress_range": [0.1, 0.25],
    "medium_stress_range": [0.25, 0.45],
    "high_stress_gte": 0.45
  },
  "class_percentages": {
    "background": 0.0,
    "normal": 0.0,
    "low_stress": 0.0,
    "medium_stress": 0.0,
    "high_stress": 0.0
  },
  "assessment": "Normal condition",
  "explanation": {
    "summary": "The assessment is calculated from vegetation pixels with NDVI > 0.2. Median NDVI is used as the baseline, then relative deviation is calculated for each pixel.",
    "formula": "stress_score = clamp((median_ndvi - ndvi) / median_ndvi, 0, 1)",
    "reason": "The medium_stress + high_stress share determines the final condition category."
  },
  "clusters": [
    {
      "id": 1,
      "label": "High #1",
      "severity": "high",
      "area_pixels": 184,
      "max_stress": 0.84,
      "mean_ndvi": 0.31,
      "median_ndvi": 0.29,
      "mean_density": 0.41,
      "max_density": 0.67,
      "mean_stress": 0.58,
      "high_stress_percent": 73.4,
      "medium_stress_percent": 26.6,
      "low_stress_percent": 0.0
    }
  ],
  "cluster_debug": {
    "mode": "normal",
    "stress_density_min": 0.0,
    "stress_density_max": 0.67,
    "problem_mask_pixels": 912,
    "problem_mask_vegetation_percent": 26.25,
    "raw_contours": 3,
    "filtered_contours": 1,
    "min_area_pixels": 300,
    "gaussian_sigma": 12.0,
    "density_threshold": 0.55,
    "explanation": "Stress regions extracted from continuous stress density"
  },
  "images": {
    "ndvi_preview": "base64 PNG",
    "stress_map": "base64 PNG",
    "stress_clusters": "base64 PNG"
  }
}
```

### Meaning of the new fields

- `vegetation_coverage` shows the share of all valid pixels where `NDVI > 0.2`.
- `vegetation_core_coverage` shows the share of pixels that were actually used for stress calculation after edge filtering.
- `removed_edge_pixels_percent` shows what share of the original vegetation was excluded as edge pixels. All percentage and coverage fields in the API are returned on a `0..100` scale.
- `thresholds` exposes the exact thresholds so the frontend and API use the same classification.
- `explanation` provides a human-readable description of the calculation and the reason for the final assessment.
- `clusters` contains only detected density zones calculated from the smoothed continuous `stress_score` map. It returns `id`, `label`, `severity`, `area_pixels`, `max_stress`, `mean_density`, `max_density`, `mean_stress`, `high_stress_percent`, `medium_stress_percent`, `low_stress_percent`, and compatible `mean_ndvi` and `median_ndvi` fields without publishing polygon coordinates.
- `label` uses a human-readable `Severity #id` format, for example `High #1`, `Medium #2`, `Low #3`, or `Mixed #4`, so the map label and the table row refer to the same zone.
- `cluster_debug` is a temporary debug-oriented object with compact scalar metadata. It is used to inspect the `normal` / `fallback` / `empty` mode, aggregation parameters, the final `density_threshold`, and `problem_mask_vegetation_percent`; it is not an agronomic output and may change as a service field.
- `images.stress_clusters` returns a separate PNG with filled translucent polygons, contours, and short labels for the detected zones over the NDVI preview.

## Calculation method

### Vegetation mask

The base vegetation mask is built using:

```text
NDVI > 0.2
```

This mask is used for the general `vegetation_coverage` metric.

### Edge artifact filtering

Vegetation boundary pixels are often noisier than inner areas. The service first detects all vegetation with `NDVI > 0.2`, then builds a narrower vegetation core using morphological erosion. This core is used to calculate the stress score, classes, and problem zones.

If the core becomes too small after erosion, the service automatically falls back to the original vegetation mask. In that case:

- `vegetation_core_coverage` matches `vegetation_coverage`;
- `removed_edge_pixels_percent` is returned as `0.0`.

This fallback is needed so small areas do not lose useful data only because edge cleanup was too aggressive.

### Field statistics

Statistics are calculated from pixels included in the classification vegetation core:

```text
median_ndvi = median(ndvi[classification_mask])
p25_ndvi = percentile(ndvi[classification_mask], 25)
p10_ndvi = percentile(ndvi[classification_mask], 10)
```

Vegetation coverage and vegetation core coverage are calculated from all valid pixels and returned as percentages on a `0..100` scale.

### Stress score formula

```text
stress_score = clamp((median_ndvi - ndvi) / median_ndvi, 0, 1)
```

Median NDVI is used as the baseline level for the current field. The more a particular pixel falls below the median, the higher its stress score.

### Classes and exact thresholds

```text
Background / no vegetation: NDVI <= 0.2
Normal: stress < 0.10
Low stress: 0.10 <= stress < 0.25
Medium stress: 0.25 <= stress < 0.45
High stress: stress >= 0.45
```

Class shares are calculated only over the vegetation area, not over the background.

These shares remain the result of the original per-class logic based on `stress_score`; they are not recalculated from density zones.

### Final assessment

The final assessment uses the sum of `medium_stress + high_stress`, which is the share of the problem area within vegetation:

```text
problem_area > 30%: Strong heterogeneity / pronounced vegetation stress
problem_area > 15%: Moderate vegetation stress
otherwise: Normal condition
```

The final assessment, like `stats` and `class_percentages`, remains based on the original stress classes. Density zones are used only for spatial visualization and zone metadata.

### Stress clusters and problem zones

The service separately extracts density-based problem zones to show not only whole-field percentages, but also large local hotspots. The pipeline uses the continuous `stress_score` map rather than a binary mask of high-stress pixels. It:

- builds a density map with `GaussianBlur(stress_score, sigmaX=12, sigmaY=12)` inside the classification vegetation mask;
- first calculates a base mask with `density_threshold = 0.20`, measures `cluster_debug.problem_mask_vegetation_percent`, and then raises the threshold adaptively if the problem mask is too broad;
- if the base mask covers more than `70%` of vegetation, uses the p80 branch: `max(0.20, percentile(stress_density[valid], 80))`;
- if the base mask covers at least `50%` but no more than `70%` of vegetation, uses the softer p70 branch: `max(0.20, percentile(stress_density[valid], 70))`;
- otherwise keeps the base `density_threshold = 0.20`, while `cluster_debug.density_threshold` always shows the final effective threshold;
- applies elliptical morphology `close (21,21) → dilate once → open (11,11)` to merge neighboring stress islands and remove noise;
- calculates a dynamic area filter `max(300, image_area * 0.0005)` and discards zones that are too small;
- finds external contour polygons and sorts the remaining zones by severity and size;
- calculates severity separately for each contour using its own mask and assigns a label such as `High #id`, `Medium #id`, `Low #id`, or `Mixed #id`.

If the normal density pipeline does not find sufficiently large zones, the service enables a sparse-canopy fallback for sparse vegetation. In this mode, candidates are taken from plant-level stressed vegetation, then passed through a softer organic merge `close (31,31) → dilate once → open (9,9)` and a lower area filter `max(50, image_area * 0.0001)`. These fallback regions are useful for field navigation, but remain approximate plant-level aggregations rather than precise agronomic diagnostics.

For each cluster, the API returns:

- `id` and `label` in the `Severity #id` format;
- `severity`: `high`, `medium`, `low`, or `mixed`;
- `area_pixels`;
- `max_stress`;
- `mean_ndvi` and `median_ndvi`;
- `mean_density`, `max_density`, and `mean_stress`;
- `high_stress_percent`, `medium_stress_percent`, and `low_stress_percent`.

Severity is assigned for each contour using exact rules:

```text
high if high_stress_percent >= 35 or mean_stress >= 0.45
medium if medium_stress_percent >= 35 or mean_stress >= 0.25
low if low_stress_percent >= 35 or mean_stress >= 0.10
otherwise mixed
```

The API also returns compact `cluster_debug` metadata with `mode`, `stress_density_min`, `stress_density_max`, `problem_mask_pixels`, `problem_mask_vegetation_percent`, `raw_contours`, `filtered_contours`, `min_area_pixels`, `gaussian_sigma`, `density_threshold`, and `explanation`. This is a temporary debug-oriented block for inspecting the pipeline with compact scalar metadata, not a new agronomic indicator.

The `stress_clusters` map shows filled translucent polygons and contours for these zones over the NDVI preview. High zones use a red overlay, medium zones use orange, low zones use yellow, and mixed zones use purple. If no significant zones are found, the image displays `No large problem zones found`, and `cluster_debug.explanation` contains `Stress regions below configured density threshold`. This visualization helps identify spatially connected zones with elevated stress density, but it does not change field statistics, class percentages, or the final assessment.

## Possible errors

The user may see an error if:

- no file was uploaded;
- the format is not `.tif` or `.tiff`;
- the raster could not be read;
- the file contains too little vegetation at `NDVI > 0.2`;
- an error occurred during data processing.

## QA and self-check

### Basic local run

```bash
pixi run dev
```

Manual checks worth performing:

- `GET /` opens the main page;
- the browser shows the upload input and analysis button;
- the interface can open the fullscreen modal preview for results after images have been generated.

### API negative checks

Check at least two scenarios:

```text
POST /api/analyze without a file should return a clear error.
POST /api/analyze with a .txt file or another unsupported format should return a format error.
```

### API happy path

If you have a real NDVI GeoTIFF, check that `POST /api/analyze` returns:

- `stats`, `thresholds`, `class_percentages`, `assessment`, `explanation`, `clusters`, and `images`;
- top-level `cluster_debug` with compact scalar metadata and `normal`, `fallback`, or `empty` mode;
- non-empty base64 PNG values in `images.ndvi_preview`, `images.stress_map`, and `images.stress_clusters`;
- percentage fields on a `0..100` scale;
- clusters with `label`, `severity`, `max_stress`, `mean_density`, `max_density`, `mean_stress`, `high_stress_percent`, `medium_stress_percent`, `low_stress_percent`, and NDVI statistics if problem zones are found;
- in sparse-canopy scenarios, fallback regions remain approximate plant-level aggregations and should not be interpreted as an exact cause of vegetation stress.

The project does not include a sample GeoTIFF, so the happy path requires your own valid raster.

### Docker smoke test

Docker smoke testing is useful as an additional check before handoff or deployment, but it is not required for every documentation-only change.

Recommended commands:

```bash
docker build -t ndvi-stress-detection .
docker run --rm -p 8000:8000 ndvi-stress-detection
```

If `docker-compose.yml` is present, you can also check:

```bash
docker compose up --build
```

## Scientific basis and limitations of the NDVI stress heuristic

This project uses NDVI as a field-relative screening and visualization heuristic for possible vegetation stress and within-field heterogeneity. It does not diagnose the exact cause of crop stress.

- `NDVI > 0.2` is a reasonable coarse vegetation mask because official NASA and USGS NDVI guidance describes very low NDVI values as non-vegetated or barren surfaces, while sparse vegetation commonly starts around the `0.2..0.3` range.
- The stress score compares each vegetation pixel with the current field median, so it highlights weaker zones inside the same image. This is related to the broader remote-sensing idea of relative vegetation condition and NDVI anomaly-style monitoring.
- The fixed stress thresholds `0.10`, `0.25`, and `0.45`, and the problem-area thresholds `15%` and `30%`, are empirical engineering defaults for screening. They are not universal agronomic severity standards and should be calibrated for crop, growth stage, sensor, season, and local field conditions.
- Density-based problem zones are visualization metadata only. They make spatial patterns easier to inspect but do not change the core statistics, class percentages, or final assessment.

Interpret the output as `field-relative vegetation heterogeneity and possible stress zones`, not as confirmed disease, drought, nutrient deficiency, yield loss, or any other direct diagnosis. Stronger agronomic conclusions require local calibration, temporal NDVI history, additional RGB/RedEdge/NIR or thermal features, other vegetation indices such as NDRE, GNDVI, SAVI, or EVI, weather and soil context, and field validation.

Key supporting references: NASA Earth Observatory and NASA Earthdata NDVI overviews, USGS Landsat NDVI guidance, Kogan (1995) on VCI/VHI-style relative vegetation condition monitoring, FAO ASIS for affected-area vegetation health summaries, and Radočaj et al. (2023) on vegetation indices in precision agriculture.

## Method limitations

NDVI shows zones of possible vegetation stress, but it does not identify the exact cause. Identifying the cause requires additional indices, RGB/RedEdge/NIR features, image history, and field validation.

The method is sensitive to source NDVI quality, clouds, shadows, orthorectification errors, and differences in acquisition conditions.

Edge filtering and problem-zone clustering improve result readability, but they do not remove the original limitations of NDVI. Small noisy zones may disappear after morphological cleanup, while large homogeneous problem areas may become more visible. Reliable agronomic conclusions require checking results against additional data, image history, and field observations.
