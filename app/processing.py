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


def compute_vegetation_stats(ndvi: np.ndarray, threshold: float = 0.2) -> dict[str, float]:
    ndvi_values = np.asarray(ndvi, dtype="float32")
    valid_mask = np.isfinite(ndvi_values)
    valid_pixels = int(np.count_nonzero(valid_mask))

    if valid_pixels == 0:
        raise ValueError("NDVI не содержит валидных пикселей для анализа")

    vegetation_mask = valid_mask & (ndvi_values > threshold)
    vegetation_pixels = int(np.count_nonzero(vegetation_mask))

    if vegetation_pixels == 0:
        raise ValueError(f"Не найдено достаточно растительности при NDVI > {threshold}")

    vegetation_values = ndvi_values[vegetation_mask]
    return {
        "median_ndvi": float(np.median(vegetation_values)),
        "p25_ndvi": float(np.percentile(vegetation_values, 25)),
        "p10_ndvi": float(np.percentile(vegetation_values, 10)),
        "vegetation_coverage": float(vegetation_pixels / valid_pixels),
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

    class_map[vegetation & (stress_values < 0.10)] = CLASS_NORMAL
    class_map[vegetation & (stress_values >= 0.10) & (stress_values < 0.25)] = CLASS_LOW_STRESS
    class_map[vegetation & (stress_values >= 0.25) & (stress_values < 0.45)] = CLASS_MEDIUM_STRESS
    class_map[vegetation & (stress_values >= 0.45)] = CLASS_HIGH_STRESS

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


def make_vegetation_mask(ndvi: np.ndarray, threshold: float = 0.2) -> np.ndarray:
    ndvi_values = np.asarray(ndvi, dtype="float32")
    return np.isfinite(ndvi_values) & (ndvi_values > threshold)


def make_ndvi_preview_png(ndvi: np.ndarray) -> str:
    ndvi_values = np.asarray(ndvi, dtype="float32")
    finite_mask = np.isfinite(ndvi_values)

    if not np.any(finite_mask):
        raise ValueError("NDVI не содержит валидных пикселей для preview")

    finite_values = ndvi_values[finite_mask]
    min_value = float(np.min(finite_values))

    if min_value < 0.0:
        preview = (np.clip(ndvi_values, -1.0, 1.0) + 1.0) / 2.0
    else:
        preview = np.clip(ndvi_values, 0.0, 1.0)

    image = np.zeros(ndvi_values.shape, dtype="uint8")
    image[finite_mask] = np.round(preview[finite_mask] * 255.0).astype("uint8")
    return _encode_png_base64(image)


def make_stress_map_png(class_map: np.ndarray) -> str:
    classes = np.asarray(class_map, dtype="uint8")
    image_rgb = np.zeros((*classes.shape, 3), dtype="uint8")

    image_rgb[classes == CLASS_BACKGROUND] = (45, 45, 45)
    image_rgb[classes == CLASS_NORMAL] = (70, 170, 60)
    image_rgb[classes == CLASS_LOW_STRESS] = (240, 220, 40)
    image_rgb[classes == CLASS_MEDIUM_STRESS] = (255, 140, 0)
    image_rgb[classes == CLASS_HIGH_STRESS] = (220, 40, 40)

    return _encode_png_base64(cv2.cvtColor(image_rgb, cv2.COLOR_RGB2BGR))


def _percentage(part: int, total: int) -> float:
    if total <= 0:
        return 0.0
    return float(part / total * 100.0)


def _encode_png_base64(image: np.ndarray) -> str:
    success, buffer = cv2.imencode(".png", image)
    if not success:
        raise ValueError("Не удалось сформировать PNG изображение")
    return base64.b64encode(buffer).decode("ascii")
