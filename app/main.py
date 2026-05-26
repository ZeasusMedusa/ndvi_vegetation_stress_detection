import shutil
import tempfile
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .processing import (
    classify_stress,
    compute_assessment,
    compute_stress_map,
    compute_vegetation_stats,
    create_analysis_explanation,
    extract_stress_clusters,
    get_thresholds,
    make_ndvi_preview_png,
    make_stress_clusters_png,
    make_stress_map_png,
    make_vegetation_masks,
    normalize_ndvi,
    read_ndvi_file,
    summarize_classes,
)


app = FastAPI(title="NDVI Vegetation Stress Detection")

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
INDEX_PATH = STATIC_DIR / "index.html"
SUPPORTED_EXTENSIONS = {".tif", ".tiff"}


@app.get("/", response_class=FileResponse)
def index() -> FileResponse:
    if not INDEX_PATH.is_file():
        raise HTTPException(status_code=500, detail="Файл интерфейса app/static/index.html не найден")
    return FileResponse(INDEX_PATH, media_type="text/html")


@app.post("/api/analyze")
async def analyze(ndvi: UploadFile | None = File(default=None)) -> dict[str, Any]:
    if ndvi is None or not ndvi.filename:
        raise HTTPException(status_code=400, detail="Файл NDVI GeoTIFF не загружен")

    suffix = Path(ndvi.filename).suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise HTTPException(status_code=400, detail="Поддерживаются только файлы .tif и .tiff")

    temp_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as temp_file:
            temp_path = temp_file.name
            await ndvi.seek(0)
            shutil.copyfileobj(ndvi.file, temp_file)

        result = _analyze_temp_file(temp_path)
        return _to_builtin(result)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Ошибка обработки данных: {exc}") from exc
    finally:
        if temp_path is not None:
            Path(temp_path).unlink(missing_ok=True)
        await ndvi.close()


def _analyze_temp_file(path: str) -> dict[str, Any]:
    raw_ndvi = read_ndvi_file(path)
    normalized_ndvi = normalize_ndvi(raw_ndvi)
    stats = compute_vegetation_stats(normalized_ndvi)
    vegetation_masks = make_vegetation_masks(normalized_ndvi)
    classification_mask = vegetation_masks["classification_mask"]
    stress_map = compute_stress_map(normalized_ndvi, stats["median_ndvi"], classification_mask)
    class_map = classify_stress(stress_map, classification_mask)
    class_percentages = summarize_classes(class_map, classification_mask)
    assessment = compute_assessment(class_percentages)
    clusters = extract_stress_clusters(class_map, normalized_ndvi, classification_mask)

    return {
        "stats": stats,
        "thresholds": get_thresholds(),
        "class_percentages": class_percentages,
        "assessment": assessment,
        "explanation": create_analysis_explanation(stats, class_percentages, assessment),
        "clusters": clusters,
        "images": {
            "ndvi_preview": make_ndvi_preview_png(normalized_ndvi),
            "stress_map": make_stress_map_png(class_map),
            "stress_clusters": make_stress_clusters_png(
                class_map,
                normalized_ndvi,
                classification_mask,
                clusters,
            ),
        },
    }


def _to_builtin(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _to_builtin(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [_to_builtin(item) for item in value]
    if _is_numpy_scalar(value):
        return value.item()
    return value


def _is_numpy_scalar(value: Any) -> bool:
    return hasattr(value, "item") and type(value).__module__.startswith("numpy")


app.mount("/", StaticFiles(directory=STATIC_DIR), name="static")
