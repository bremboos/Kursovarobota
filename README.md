# Спотворення зображень при афінних перетвореннях — Веб-застосунок (FastAPI + 3НФ БД)

Клієнт-серверний веб-застосунок для **macOS (Apple Silicon)**, розроблений для курсової роботи на тему **«Спотворення зображень при афінних перетвореннях»**. Система поєднує векторизоване математичне ядро обчислення моментів зображення на чистому NumPy (`float64`), REST API бекенд на **FastAPI**, реляційну базу даних у **3-й нормальній формі (3НФ)** (**SQLAlchemy 2.0 + Alembic**, SQLite за замовчуванням із підтримкою PostgreSQL) та інтерактивний темний веб-інтерфейс із графіками **Chart.js**.

---

## 1. Архітектура та структура проєкту

```text
pythonkyrsova/
├── alembic.ini                     # Конфігурація міграцій Alembic
├── alembic/
│   ├── env.py                      # Підключення моделей SQLAlchemy 2.0
│   └── versions/
│       └── 0001_initial_3nf_schema.py
├── app/
│   ├── main.py                     # Точка входу FastAPI, CORS, статика, /api/health, /docs
│   ├── database.py                 # Підключення до SQLite / PostgreSQL (PRAGMA foreign_keys=ON)
│   ├── models.py                   # ORM-моделі реляційної БД у 3НФ (FK, ON DELETE CASCADE, CHECK)
│   ├── schemas.py                  # Pydantic v2 DTO-схеми запитів і відповідей
│   ├── routers/
│   │   ├── images.py               # Ендпоінти каталогу та завантаження зображень
│   │   ├── experiments.py          # Прев'ю, CRUD журналу експериментів та CSV-експорт
│   │   └── analytics.py            # SQL GROUP BY зведення та серійні прогони (sweep)
│   └── services/
│       ├── moments_math.py         # Математичне ядро моментів Ху та Флуссера на чистому NumPy
│       ├── image_generator.py      # Процедурні пресети (460×460), обробка фото, малювання оверлею
│       ├── analytics.py            # Сервіс SQL-агрегації та серійних розрахунків
│       └── seed.py                 # Автоматичне наповнення довідників і пресетів
├── static/
│   ├── index.html                  # Клієнтський інтерфейс українською (3 вкладки)
│   ├── styles.css                  # Темна тема оформлення
│   ├── app.js                      # Робота з REST API (fetch) та графіки Chart.js
│   └── vendor/chart.umd.min.js     # Локальна копія Chart.js для автономної роботи без інтернету
├── tests/
│   ├── test_moments.py             # Модульні тести точності формул відносно cv2.moments()
│   └── test_api.py                 # Інтеграційні тести REST API та цілісності 3НФ БД
└── requirements.txt
```

---

## 2. Реляційна база даних у 3-й нормальній формі (3НФ)

База даних спроєктована без транзитивних залежностей і дублювання обчислюваних груп полів, із суворим контролем посилальної цілісності (`FOREIGN KEY`, `ON DELETE CASCADE`, `ON DELETE RESTRICT`, обмеження `CHECK` та індекси):

1. **`images`** — каталог вхідних зображень (`id` PK, `name`, `source_type` ∈ `{'preset', 'uploaded'}`, `preset_key`, `width`, `height`, `file_path`, `created_at`).
2. **`image_baseline_moments`** — базові моменти еталона у зв'язку `1:1` (`image_id` PK/FK → `images.id ON DELETE CASCADE`, `m00`, `xc`, `yc`, `theta`, `mu20`, `mu02`, `mu11`, `mu30`, `mu03`, `hu1..hu3`, `flusser_i1..i2`).
3. **`interpolation_methods`** — нормалізований довідник методів інтерполяції (`id` PK, `code` UNIQUE ∈ `{'NEAREST', 'LINEAR', 'CUBIC', 'LANCZOS4'}`, `title_uk`, `cv2_flag`).
4. **`experiments`** — журнал параметрів афінних перетворень (`id` PK, `image_id` FK → `images.id ON DELETE CASCADE`, `interpolation_id` FK → `interpolation_methods.id`, `title`, `description`, `angle_deg`, `scale_x`, `scale_y`, `shear_x`, `shear_y`, `shift_x`, `shift_y`, `matrix_json`, `result_image_path`, `created_at`).
5. **`experiment_metrics`** — розраховані моменти після перетворення та відносні похибки $\Delta\%$ у зв'язку `1:1` (`experiment_id` PK/FK → `experiments.id ON DELETE CASCADE`, усі моменти + `err_m00`, `err_hu1..3`, `err_flusser_i1..2`).

---

## 3. Встановлення та запуск на macOS (Apple Silicon)

```bash
# 1. Створення та активація віртуального середовища
python3 -m venv .venv
source .venv/bin/activate

# 2. Встановлення залежностей
pip install -r requirements.txt

# 3. Застосування міграцій бази даних Alembic (створює affine_lab.db)
alembic upgrade head

# 4. Запуск автоматичних тестів
pytest -v

# 5. Запуск веб-сервера Uvicorn
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Після запуску відкрийте у браузері:
- Веб-інтерфейс лабораторії: **http://127.0.0.1:8000**
- Інтерактивна документація OpenAPI 3 / Swagger UI: **http://127.0.0.1:8000/docs**

### Переключення на PostgreSQL (опційно)
```bash
export DATABASE_URL="postgresql+psycopg://user:password@localhost:5432/affine_lab"
alembic upgrade head
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

---

## 4. Основні REST API ендпоінти та приклади `curl`

### Перевірка стану сервера та БД
```bash
curl -s http://127.0.0.1:8000/api/health | python3 -m json.tool
```

### Отримання списку зображень із базовими моментами
```bash
curl -s http://127.0.0.1:8000/api/images | python3 -m json.tool
```

### Завантаження власного зображення (`multipart/form-data`)
```bash
curl -X POST http://127.0.0.1:8000/api/images/upload \
  -F "file=@/шлях/до/фото.png" \
  -F "name=Тестовий об'єкт" \
  -F "bg_threshold=25"
```

### Швидкий прев'ю-розрахунок без запису в БД
```bash
curl -s -X POST http://127.0.0.1:8000/api/experiments/preview \
  -H "Content-Type: application/json" \
  -d '{
    "image_id": 1,
    "interpolation_code": "CUBIC",
    "angle_deg": 35.0,
    "scale_x": 0.8,
    "scale_y": 0.8,
    "shear_x": 0.0,
    "shear_y": 0.0,
    "shift_x": 0.0,
    "shift_y": 0.0
  }' | python3 -m json.tool
```

### Збереження експерименту в БД (`201 Created`)
```bash
curl -s -X POST http://127.0.0.1:8000/api/experiments \
  -H "Content-Type: application/json" \
  -d '{
    "image_id": 1,
    "interpolation_code": "CUBIC",
    "title": "Тест горизонтального скосу 0.30",
    "description": "Перевірка стійкості інваріантів Флуссера",
    "shear_x": 0.30
  }' | python3 -m json.tool
```

### Оновлення назви експерименту, експорт у CSV та SQL-аналітика
```bash
# Оновлення назви
curl -s -X PATCH http://127.0.0.1:8000/api/experiments/1 \
  -H "Content-Type: application/json" \
  -d '{"title": "Скіс 0.30 (для розділу 3 курсової)"}'

# Завантаження CSV-звіту
curl -fL http://127.0.0.1:8000/api/experiments/export/csv -o experiments_report.csv

# Зведена SQL-аналітика GROUP BY за методами інтерполяції
curl -s http://127.0.0.1:8000/api/analytics/summary | python3 -m json.tool
```
