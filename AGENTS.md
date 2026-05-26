# Project

`ndvi_stress_detection` — простой локальный веб-сервис для оценки угнетённости растительности по NDVI GeoTIFF.

## Stack

Использовать только:

- Backend: FastAPI
- Frontend: HTML + CSS + vanilla JavaScript
- Python package/environment manager: Pixi
- NDVI raster processing: rasterio + numpy + cv2
- Docker
- Docker Compose

Не использовать:

- React
- TypeScript
- database
- Celery
- authentication
- heavy frontend frameworks

## Package manager

Для Python-зависимостей использовать Pixi.

Pixi должен управлять окружением через `pixi.toml` и `pixi.lock`. Команды Pixi вроде `pixi init`, `pixi add`, `pixi run` являются базовым способом создания окружения, добавления зависимостей и запуска команд. Pixi поддерживает задачи через `[tasks]` в `pixi.toml`.

Ожидаемые зависимости:

```bash
pixi add python fastapi uvicorn rasterio numpy opencv pillow
```

Добавить task для запуска приложения:

```toml
[tasks]
dev = "uvicorn app.main:app --reload --host 127.0.0.1 --port 8000"
```

Запуск:

```bash
pixi run dev
```

## Docker with Pixi

Для Docker использовать Pixi корректно через multi-stage build.

Pixi можно брать из официального image:

```dockerfile
FROM ghcr.io/prefix-dev/pixi:0.69.0 AS build
```

Pixi-документация рекомендует multi-stage подход: установить окружение в build-stage, затем перенести готовое `.pixi/envs/prod` в production image и запускать приложение через shell-hook, чтобы Pixi не требовался в финальном контейнере.

Создать `Dockerfile`:

```dockerfile
FROM ghcr.io/prefix-dev/pixi:0.69.0 AS build

WORKDIR /app

COPY pixi.toml pixi.lock ./
COPY app ./app
COPY README.md ./

RUN pixi install --locked -e prod

RUN pixi shell-hook -e prod -s bash > /shell-hook
RUN echo '#!/bin/bash' > /app/entrypoint.sh
RUN cat /shell-hook >> /app/entrypoint.sh
RUN echo 'exec "$@"' >> /app/entrypoint.sh
RUN chmod +x /app/entrypoint.sh


FROM ubuntu:24.04 AS production

WORKDIR /app

COPY --from=build /app/.pixi/envs/prod /app/.pixi/envs/prod
COPY --from=build /app/entrypoint.sh /app/entrypoint.sh
COPY --from=build /app/app /app/app

EXPOSE 8000

ENTRYPOINT ["/app/entrypoint.sh"]

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

В `pixi.toml` обязательно должен быть environment `prod`:

```toml
[project]
name = "ndvi_stress_detection"
version = "0.1.0"
channels = ["conda-forge"]
platforms = ["linux-64"]

[dependencies]
python = ">=3.11"
fastapi = "*"
uvicorn = "*"
rasterio = "*"
numpy = "*"
opencv = "*"
pillow = "*"
python-multipart = "*"

[feature.prod.dependencies]

[environments]
prod = ["prod"]

[tasks]
dev = "uvicorn app.main:app --reload --host 127.0.0.1 --port 8000"
start = "uvicorn app.main:app --host 0.0.0.0 --port 8000"
```

Добавить `.dockerignore`:

```gitignore
.pixi/
.git/
__pycache__/
*.pyc
.env
.venv/
node_modules/
```

Сборка:

```bash
docker build -t ndvi-stress-detection .
```

Запуск:

```bash
docker run --rm -p 8000:8000 ndvi-stress-detection
```

После запуска приложение должно быть доступно:

```text
http://127.0.0.1:8000
```

Важно:

- не устанавливать зависимости через `pip` внутри Dockerfile
- не использовать `requirements.txt`
- не запускать `pixi run` в production-stage
- использовать `pixi install --locked -e prod`
- финальный контейнер должен запускать `uvicorn` уже внутри активированного Pixi environment через `entrypoint.sh`

## Project structure

```text
ndvi_stress_detection/
  AGENTS.md
  pixi.toml
  pixi.lock
  README.md
  Dockerfile
  app/
    main.py
    processing.py
    static/
      index.html
      style.css
      app.js
```

## Backend requirements

`app/main.py` должен содержать FastAPI-приложение.

Routes:

```text
GET /
POST /api/analyze
```

`GET /` отдаёт `app/static/index.html`.

`POST /api/analyze` принимает файл `ndvi.tif` / `.tiff`, сохраняет во временный файл, запускает анализ и возвращает JSON.

Ответ API:

```json
{
  "stats": {
    "median_ndvi": 0.0,
    "p25_ndvi": 0.0,
    "p10_ndvi": 0.0,
    "vegetation_coverage": 0.0
  },
  "class_percentages": {
    "background": 0.0,
    "normal": 0.0,
    "low_stress": 0.0,
    "medium_stress": 0.0,
    "high_stress": 0.0
  },
  "assessment": "string",
  "images": {
    "ndvi_preview": "base64_png",
    "stress_map": "base64_png"
  }
}
```

## Processing requirements

Вся логика обработки должна быть в `app/processing.py`.

Сделать чистые функции:

```python
read_ndvi_file(path) -> np.ndarray
normalize_ndvi(array) -> np.ndarray
compute_vegetation_stats(ndvi, threshold=0.2) -> dict
compute_stress_map(ndvi, median_ndvi, vegetation_mask) -> np.ndarray
classify_stress(stress_map, vegetation_mask) -> np.ndarray
summarize_classes(class_map, vegetation_mask) -> dict
```

NDVI читать через `rasterio`.

Использовать первый raster band, если файл содержит готовый NDVI.

Обработка значений:

- `NaN`, `inf`, `nodata` игнорировать
- если NDVI уже в диапазоне `[-1, 1]`, использовать напрямую
- если NDVI в диапазоне `[0, 1]`, использовать напрямую
- если данные выглядят как `uint8 0..255`, нормализовать в `[0, 1]`
- если vegetation pixels слишком мало, вернуть ошибку

## Stress algorithm

Vegetation mask:

```python
vegetation_mask = ndvi > 0.2
```

Field statistics:

```python
median_ndvi = median(ndvi[vegetation_mask])
p25_ndvi = percentile(ndvi[vegetation_mask], 25)
p10_ndvi = percentile(ndvi[vegetation_mask], 10)
vegetation_coverage = vegetation_pixels / valid_pixels
```

Stress score:

```python
stress_score = clamp((median_ndvi - ndvi) / median_ndvi, 0, 1)
```

Classification:

```text
background: NDVI <= 0.2
normal: stress_score < 0.10
low_stress: 0.10 <= stress_score < 0.25
medium_stress: 0.25 <= stress_score < 0.45
high_stress: stress_score >= 0.45
```

## Assessment logic

Считать долю классов только по vegetation area.

```python
problem_area = medium_stress + high_stress
```

Rules:

```text
problem_area > 30%:
  "Сильная неоднородность / выраженная угнетённость"

problem_area > 15%:
  "Умеренная угнетённость"

otherwise:
  "Состояние в пределах нормы"
```

## Frontend requirements

Frontend должен быть простым:

- `index.html`
- `style.css`
- `app.js`

На странице должно быть:

- upload input для `.tif/.tiff`
- кнопка анализа
- блок ошибки
- NDVI preview
- stress class map
- таблица статистики
- таблица процентов по классам
- итоговая текстовая оценка

JavaScript должен отправлять файл через `fetch('/api/analyze', FormData)`.

Не использовать npm, bundler, React, Vue или TypeScript.

## Visualization

Для генерации preview использовать Python.

Можно использовать:

- numpy
- cv2
- pillow

`ndvi_preview`:

- нормализовать NDVI в `0..255`
- сделать PNG base64

`stress_map`:

- background: тёмный/серый
- normal: зелёный
- low_stress: жёлтый
- medium_stress: оранжевый
- high_stress: красный

## Error handling

API должен возвращать понятные ошибки:

- файл не загружен
- неподдерживаемый формат
- не удалось прочитать raster
- не найдено достаточно растительности при `NDVI > 0.2`
- ошибка обработки данных

Frontend должен отображать ошибку пользователю.

## README

`README.md` должен содержать:

- что делает проект
- как установить Pixi
- как установить зависимости
- как запустить через `pixi run dev`
- какие форматы поддерживаются
- как работает NDVI stress formula
- ограничения метода

Обязательно указать ограничение:

```text
NDVI показывает зоны возможной угнетённости, но не определяет точную причину.
Для определения причины нужны дополнительные индексы, RGB/RedEdge/NIR признаки,
история снимков и полевая валидация.
```

## Code style

Код должен быть простым, читаемым и без лишней архитектуры.

Предпочтения:

- маленькие функции
- явная обработка ошибок
- type hints
- no global mutable state
- no hidden side effects
- comments only where logic is non-obvious

## Final self-check

После реализации проверить:

```text
pixi run dev
```

И убедиться:

- главная страница открывается
- файл отправляется на `/api/analyze`
- API возвращает JSON
- изображения приходят как base64 PNG
- frontend отображает статистику
- ошибки отображаются нормально
- нет псевдокода
