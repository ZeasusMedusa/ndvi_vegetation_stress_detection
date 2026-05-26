import base64
from pathlib import Path

import cv2
import numpy as np
import rasterio


CLASS_BACKGROUND = 0
CLASS_NORMAL = 1
CLASS_LOW_STRESS = 2
CLASS_MEDIUM_STRESS = 3
CLASS_HIGH_STRESS = 4

VEGETATION_NDVI_THRESHOLD = 0.2
NORMAL_STRESS_LT = 0.10
LOW_STRESS_MIN = 0.10
LOW_STRESS_MAX = 0.25
MEDIUM_STRESS_MIN = 0.25
MEDIUM_STRESS_MAX = 0.45
HIGH_STRESS_GTE = 0.45

MIN_CORE_PIXELS = 50
MIN_CORE_ORIGINAL_RATIO = 0.25
CLUSTER_MIN_AREA_PIXELS = 50
CLUSTER_LIMIT = 10

STRESS_FORMULA_TEXT = "stress_score = clamp((median_ndvi - ndvi) / median_ndvi, 0, 1)"


def read_ndvi_file(path: str | Path) -> np.ndarray:
    try:
        with rasterio.open(path) as dataset:
            band = dataset.read(1, masked=True)
            ndvi = band.astype("float32").filled(np.nan)

            if dataset.nodata is not None:
                nodata = np.float32(dataset.nodata)
                ndvi[np.isclose(ndvi, nodata)] = np.nan
    except Exception as exc:
        raise ValueError(f"Не удалось прочитать raster: {exc}") from exc

    ndvi[~np.isfinite(ndvi)] = np.nan
    return ndvi


def normalize_ndvi(array: np.ndarray) -> np.ndarray:
    source = np.asarray(array)
    ndvi = source.astype("float32", copy=True)
    ndvi[~np.isfinite(ndvi)] = np.nan

    finite_mask = np.isfinite(ndvi)
    if not np.any(finite_mask):
        raise ValueError("NDVI не содержит валидных числовых значений")

    finite_values = ndvi[finite_mask]
    min_value = float(np.min(finite_values))
    max_value = float(np.max(finite_values))

    if min_value >= -1.0 and max_value <= 1.0:
        return ndvi

    if min_value >= 0.0 and max_value <= 255.0:
        return ndvi / np.float32(255.0)

    if min_value == max_value:
        ndvi[finite_mask] = 1.0 if max_value > 0.0 else 0.0
        return ndvi

    normalized = (ndvi - np.float32(min_value)) / np.float32(max_value - min_value)
    normalized[~finite_mask] = np.nan
    return normalized.astype("float32", copy=False)


def compute_vegetation_stats(
    ndvi: np.ndarray,
    threshold: float = VEGETATION_NDVI_THRESHOLD,
) -> dict[str, float]:
    ndvi_values = np.asarray(ndvi, dtype="float32")
    valid_mask = np.isfinite(ndvi_values)
    valid_pixels = int(np.count_nonzero(valid_mask))

    if valid_pixels == 0:
        raise ValueError("NDVI не содержит валидных пикселей для анализа")

    vegetation_mask = valid_mask & (ndvi_values > threshold)
    vegetation_pixels = int(np.count_nonzero(vegetation_mask))

    if vegetation_pixels == 0:
        raise ValueError(f"Не найдено достаточно растительности при NDVI > {threshold}")

    classification_mask = make_vegetation_core_mask(vegetation_mask)
    classification_pixels = int(np.count_nonzero(classification_mask))
    vegetation_values = ndvi_values[classification_mask]

    return {
        "median_ndvi": float(np.median(vegetation_values)),
        "p25_ndvi": float(np.percentile(vegetation_values, 25)),
        "p10_ndvi": float(np.percentile(vegetation_values, 10)),
        "vegetation_coverage": _percentage(vegetation_pixels, valid_pixels),
        "vegetation_core_coverage": _percentage(classification_pixels, valid_pixels),
        "removed_edge_pixels_percent": _percentage(
            vegetation_pixels - classification_pixels,
            vegetation_pixels,
        ),
    }


def compute_stress_map(
    ndvi: np.ndarray,
    median_ndvi: float,
    vegetation_mask: np.ndarray,
) -> np.ndarray:
    if not np.isfinite(median_ndvi) or median_ndvi <= 0.0:
        raise ValueError("Медиана NDVI должна быть положительной для расчёта stress score")

    ndvi_values = np.asarray(ndvi, dtype="float32")
    vegetation_values = np.asarray(vegetation_mask, dtype=bool)

    if ndvi_values.shape != vegetation_values.shape:
        raise ValueError("Размеры NDVI и vegetation_mask должны совпадать")

    vegetation = vegetation_values & np.isfinite(ndvi_values)

    stress_map = np.zeros(ndvi_values.shape, dtype="float32")
    np.divide(
        np.float32(median_ndvi) - ndvi_values,
        np.float32(median_ndvi),
        out=stress_map,
        where=vegetation,
    )
    np.clip(stress_map, 0.0, 1.0, out=stress_map)
    stress_map[~vegetation] = 0.0
    return stress_map


def classify_stress(stress_map: np.ndarray, vegetation_mask: np.ndarray) -> np.ndarray:
    stress_values = np.asarray(stress_map, dtype="float32")
    vegetation_values = np.asarray(vegetation_mask, dtype=bool)

    if stress_values.shape != vegetation_values.shape:
        raise ValueError("Размеры stress_map и vegetation_mask должны совпадать")

    vegetation = vegetation_values & np.isfinite(stress_values)

    class_map = np.full(stress_values.shape, CLASS_BACKGROUND, dtype="uint8")

    class_map[vegetation & (stress_values < NORMAL_STRESS_LT)] = CLASS_NORMAL
    class_map[
        vegetation & (stress_values >= LOW_STRESS_MIN) & (stress_values < LOW_STRESS_MAX)
    ] = CLASS_LOW_STRESS
    class_map[
        vegetation & (stress_values >= MEDIUM_STRESS_MIN) & (stress_values < MEDIUM_STRESS_MAX)
    ] = CLASS_MEDIUM_STRESS
    class_map[vegetation & (stress_values >= HIGH_STRESS_GTE)] = CLASS_HIGH_STRESS

    return class_map


def summarize_classes(class_map: np.ndarray, vegetation_mask: np.ndarray) -> dict[str, float]:
    classes = np.asarray(class_map, dtype="uint8")
    vegetation = np.asarray(vegetation_mask, dtype=bool)

    if classes.shape != vegetation.shape:
        raise ValueError("Размеры class_map и vegetation_mask должны совпадать")

    total_pixels = int(classes.size)
    vegetation_pixels = int(np.count_nonzero(vegetation))

    if total_pixels == 0:
        raise ValueError("Карта классов не содержит пикселей")
    if vegetation_pixels == 0:
        raise ValueError("Не найдено достаточно растительности для расчёта долей классов")

    background_pixels = total_pixels - vegetation_pixels

    return {
        "background": _percentage(background_pixels, total_pixels),
        "normal": _percentage(
            np.count_nonzero(vegetation & (classes == CLASS_NORMAL)),
            vegetation_pixels,
        ),
        "low_stress": _percentage(
            np.count_nonzero(vegetation & (classes == CLASS_LOW_STRESS)),
            vegetation_pixels,
        ),
        "medium_stress": _percentage(
            np.count_nonzero(vegetation & (classes == CLASS_MEDIUM_STRESS)),
            vegetation_pixels,
        ),
        "high_stress": _percentage(
            np.count_nonzero(vegetation & (classes == CLASS_HIGH_STRESS)),
            vegetation_pixels,
        ),
    }


def compute_assessment(class_percentages: dict[str, float]) -> str:
    problem_area = class_percentages.get("medium_stress", 0.0) + class_percentages.get(
        "high_stress",
        0.0,
    )

    if problem_area > 30.0:
        return "Сильная неоднородность / выраженная угнетённость"
    if problem_area > 15.0:
        return "Умеренная угнетённость"
    return "Состояние в пределах нормы"


def make_vegetation_mask(
    ndvi: np.ndarray,
    threshold: float = VEGETATION_NDVI_THRESHOLD,
) -> np.ndarray:
    return make_classification_mask(ndvi, threshold)


def make_original_vegetation_mask(
    ndvi: np.ndarray,
    threshold: float = VEGETATION_NDVI_THRESHOLD,
) -> np.ndarray:
    ndvi_values = np.asarray(ndvi, dtype="float32")
    return np.isfinite(ndvi_values) & (ndvi_values > threshold)


def make_classification_mask(
    ndvi: np.ndarray,
    threshold: float = VEGETATION_NDVI_THRESHOLD,
) -> np.ndarray:
    return make_vegetation_core_mask(make_original_vegetation_mask(ndvi, threshold))


def make_vegetation_masks(
    ndvi: np.ndarray,
    threshold: float = VEGETATION_NDVI_THRESHOLD,
) -> dict[str, np.ndarray]:
    vegetation_mask = make_original_vegetation_mask(ndvi, threshold)
    classification_mask = make_vegetation_core_mask(vegetation_mask)
    return {
        "vegetation_mask": vegetation_mask,
        "classification_mask": classification_mask,
    }


def make_vegetation_core_mask(vegetation_mask: np.ndarray) -> np.ndarray:
    vegetation = np.asarray(vegetation_mask, dtype=bool)
    original_pixels = int(np.count_nonzero(vegetation))

    if original_pixels == 0:
        return vegetation.copy()

    kernel = np.ones((3, 3), dtype="uint8")
    core_mask = cv2.erode(vegetation.astype("uint8"), kernel, iterations=1).astype(bool)
    core_pixels = int(np.count_nonzero(core_mask))

    if core_pixels < MIN_CORE_PIXELS or core_pixels < original_pixels * MIN_CORE_ORIGINAL_RATIO:
        return vegetation.copy()

    return core_mask


def make_ndvi_preview_png(ndvi: np.ndarray) -> str:
    ndvi_values = np.asarray(ndvi, dtype="float32")
    finite_mask = np.isfinite(ndvi_values)

    return create_ndvi_colormap_preview(ndvi_values, finite_mask)


def create_ndvi_colormap_preview(ndvi: np.ndarray, valid_mask: np.ndarray) -> str:
    ndvi_values = np.asarray(ndvi, dtype="float32")
    valid_values = np.asarray(valid_mask, dtype=bool)

    if ndvi_values.shape != valid_values.shape:
        raise ValueError("Размеры NDVI и valid_mask должны совпадать")

    valid = valid_values & np.isfinite(ndvi_values)

    if not np.any(valid):
        raise ValueError("NDVI не содержит валидных пикселей для preview")

    image_rgb = np.full((*ndvi_values.shape, 3), (45, 45, 45), dtype="uint8")
    scaled = (np.clip(ndvi_values, -1.0, 1.0) + 1.0) / 2.0

    low_mask = valid & (scaled <= 0.5)
    high_mask = valid & (scaled > 0.5)

    if np.any(low_mask):
        low_factor = (scaled[low_mask] / 0.5).reshape(-1, 1)
        image_rgb[low_mask] = _interpolate_color((220, 40, 40), (240, 220, 40), low_factor)

    if np.any(high_mask):
        high_factor = ((scaled[high_mask] - 0.5) / 0.5).reshape(-1, 1)
        image_rgb[high_mask] = _interpolate_color((240, 220, 40), (70, 170, 60), high_factor)

    return _encode_png_base64(cv2.cvtColor(image_rgb, cv2.COLOR_RGB2BGR))


def make_stress_map_png(class_map: np.ndarray) -> str:
    classes = np.asarray(class_map, dtype="uint8")
    image_rgb = np.zeros((*classes.shape, 3), dtype="uint8")

    image_rgb[classes == CLASS_BACKGROUND] = (45, 45, 45)
    image_rgb[classes == CLASS_NORMAL] = (70, 170, 60)
    image_rgb[classes == CLASS_LOW_STRESS] = (240, 220, 40)
    image_rgb[classes == CLASS_MEDIUM_STRESS] = (255, 140, 0)
    image_rgb[classes == CLASS_HIGH_STRESS] = (220, 40, 40)

    return _encode_png_base64(cv2.cvtColor(image_rgb, cv2.COLOR_RGB2BGR))


def extract_stress_clusters(
    class_map: np.ndarray,
    ndvi: np.ndarray,
    valid_mask: np.ndarray,
    min_area_pixels: int = CLUSTER_MIN_AREA_PIXELS,
) -> list[dict[str, object]]:
    classes = np.asarray(class_map, dtype="uint8")
    ndvi_values = np.asarray(ndvi, dtype="float32")
    valid_values = np.asarray(valid_mask, dtype=bool)

    if classes.shape != ndvi_values.shape or classes.shape != valid_values.shape:
        raise ValueError("Размеры class_map, NDVI и valid_mask должны совпадать")

    valid = valid_values & np.isfinite(ndvi_values)

    problem_mask = _make_cluster_problem_mask(classes, valid)
    if not np.any(problem_mask):
        return []

    labels_count, labels, stats, _ = cv2.connectedComponentsWithStats(
        _morph_problem_mask(problem_mask).astype("uint8"),
        connectivity=8,
    )
    clusters = []

    for component_id in range(1, labels_count):
        area_pixels = int(stats[component_id, cv2.CC_STAT_AREA])
        if area_pixels < min_area_pixels:
            continue

        component_mask = labels == component_id
        component_problem = component_mask & problem_mask
        stress_pixels = int(np.count_nonzero(component_problem))
        if stress_pixels == 0:
            continue

        high_pixels = int(np.count_nonzero(component_problem & (classes == CLASS_HIGH_STRESS)))
        medium_pixels = int(np.count_nonzero(component_problem & (classes == CLASS_MEDIUM_STRESS)))
        high_percent = _percentage(high_pixels, stress_pixels)
        medium_percent = _percentage(medium_pixels, stress_pixels)
        ndvi_component_values = ndvi_values[component_problem]

        clusters.append(
            {
                "severity": _cluster_severity(high_percent, medium_percent),
                "area_pixels": area_pixels,
                "bbox": {
                    "x": int(stats[component_id, cv2.CC_STAT_LEFT]),
                    "y": int(stats[component_id, cv2.CC_STAT_TOP]),
                    "width": int(stats[component_id, cv2.CC_STAT_WIDTH]),
                    "height": int(stats[component_id, cv2.CC_STAT_HEIGHT]),
                },
                "mean_ndvi": float(np.mean(ndvi_component_values)),
                "median_ndvi": float(np.median(ndvi_component_values)),
                "high_stress_percent": high_percent,
                "medium_stress_percent": medium_percent,
            },
        )

    severity_priority = {"high": 0, "mixed": 1, "medium": 2}
    clusters.sort(
        key=lambda cluster: (
            severity_priority[str(cluster["severity"])],
            -int(cluster["area_pixels"]),
        ),
    )

    top_clusters = clusters[:CLUSTER_LIMIT]
    for index, cluster in enumerate(top_clusters, start=1):
        cluster["id"] = index

    return top_clusters


def make_stress_clusters_png(
    class_map: np.ndarray,
    ndvi: np.ndarray,
    valid_mask: np.ndarray,
    clusters: list[dict[str, object]] | None = None,
) -> str:
    classes = np.asarray(class_map, dtype="uint8")
    ndvi_values = np.asarray(ndvi, dtype="float32")
    valid_values = np.asarray(valid_mask, dtype=bool)

    if classes.shape != ndvi_values.shape or classes.shape != valid_values.shape:
        raise ValueError("Размеры class_map, NDVI и valid_mask должны совпадать")

    valid = valid_values & np.isfinite(ndvi_values)

    if clusters is None:
        clusters = extract_stress_clusters(classes, ndvi_values, valid)

    background_png = create_ndvi_colormap_preview(ndvi_values, valid)
    background = _decode_png_base64(background_png)
    problem_mask = _morph_problem_mask(_make_cluster_problem_mask(classes, valid))

    overlay = background.copy()
    overlay[problem_mask] = (45, 20, 65)
    image = cv2.addWeighted(overlay, 0.35, background, 0.65, 0.0)

    contours, _ = cv2.findContours(problem_mask.astype("uint8"), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    cv2.drawContours(image, contours, -1, (210, 80, 220), 1)

    for cluster in clusters:
        bbox = cluster.get("bbox", {})
        if not isinstance(bbox, dict):
            continue
        x = int(bbox.get("x", 0))
        y = int(bbox.get("y", 0))
        width = int(bbox.get("width", 0))
        height = int(bbox.get("height", 0))
        color = _cluster_bgr_color(str(cluster.get("severity", "mixed")))
        cv2.rectangle(image, (x, y), (x + width - 1, y + height - 1), color, 2)
        cv2.putText(
            image,
            f"#{_safe_int(cluster.get('id', 0))}",
            (x, max(12, y - 4)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.45,
            color,
            1,
            cv2.LINE_AA,
        )

    return _encode_png_base64(image)


def get_thresholds() -> dict[str, object]:
    return {
        "vegetation_ndvi": VEGETATION_NDVI_THRESHOLD,
        "normal_stress_lt": NORMAL_STRESS_LT,
        "low_stress_range": [LOW_STRESS_MIN, LOW_STRESS_MAX],
        "medium_stress_range": [MEDIUM_STRESS_MIN, MEDIUM_STRESS_MAX],
        "high_stress_gte": HIGH_STRESS_GTE,
    }


def create_analysis_explanation(
    stats: dict[str, float],
    class_percentages: dict[str, float],
    assessment: str,
) -> dict[str, str]:
    problem_area = class_percentages.get("medium_stress", 0.0) + class_percentages.get(
        "high_stress",
        0.0,
    )
    median_ndvi = stats.get("median_ndvi", 0.0)
    vegetation_coverage = stats.get("vegetation_coverage", 0.0)

    return {
        "summary": (
            "Оценка сравнивает NDVI каждого пикселя растительности с медианным NDVI "
            "по внутренней маске растительности, чтобы снизить влияние краевых артефактов."
        ),
        "formula": STRESS_FORMULA_TEXT,
        "reason": (
            f"Растительность определяется как NDVI > {VEGETATION_NDVI_THRESHOLD:.2f}. "
            f"Медиана NDVI = {median_ndvi:.3f}, покрытие растительностью = "
            f"{vegetation_coverage:.1f}%. Средний и высокий стресс вместе занимают "
            f"{problem_area:.1f}% анализируемой растительности, поэтому выбрана оценка: {assessment}."
        ),
    }


def _percentage(part: int, total: int) -> float:
    if total <= 0:
        return 0.0
    return float(part / total * 100.0)


def _interpolate_color(
    start_rgb: tuple[int, int, int],
    end_rgb: tuple[int, int, int],
    factor: np.ndarray,
) -> np.ndarray:
    start = np.asarray(start_rgb, dtype="float32")
    end = np.asarray(end_rgb, dtype="float32")
    color = start + (end - start) * factor
    return np.round(np.clip(color, 0, 255)).astype("uint8")


def _make_cluster_problem_mask(class_map: np.ndarray, valid_mask: np.ndarray) -> np.ndarray:
    return (
        ((class_map == CLASS_MEDIUM_STRESS) | (class_map == CLASS_HIGH_STRESS))
        & np.asarray(valid_mask, dtype=bool)
    )


def _morph_problem_mask(problem_mask: np.ndarray) -> np.ndarray:
    kernel = np.ones((3, 3), dtype="uint8")
    mask = np.asarray(problem_mask, dtype=bool).astype("uint8")
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel, iterations=1)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel, iterations=1)
    mask = cv2.dilate(mask, kernel, iterations=1)
    return mask.astype(bool)


def _cluster_severity(high_percent: float, medium_percent: float) -> str:
    if high_percent >= 60.0:
        return "high"
    if medium_percent >= 60.0:
        return "medium"
    return "mixed"


def _cluster_bgr_color(severity: str) -> tuple[int, int, int]:
    if severity == "high":
        return (40, 40, 220)
    if severity == "medium":
        return (0, 140, 255)
    return (180, 60, 180)


def _safe_int(value: object) -> int:
    if isinstance(value, int):
        return int(value)
    if isinstance(value, float):
        return int(value)
    item_method = getattr(value, "item", None)
    if callable(item_method):
        scalar_value = item_method()
        if isinstance(scalar_value, int):
            return int(scalar_value)
        if isinstance(scalar_value, float):
            return int(scalar_value)
    return 0


def _encode_png_base64(image: np.ndarray) -> str:
    success, buffer = cv2.imencode(".png", image)
    if not success:
        raise ValueError("Не удалось сформировать PNG изображение")
    return base64.b64encode(buffer).decode("ascii")


def _decode_png_base64(image_base64: str) -> np.ndarray:
    data = np.frombuffer(base64.b64decode(image_base64), dtype="uint8")
    image = cv2.imdecode(data, cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("Не удалось прочитать PNG изображение")
    return image
