# CoDesk — веб-система бронювання коворкінг-просторів

[![CI](https://github.com/avsolohub/codesk/actions/workflows/ci.yml/badge.svg)](https://github.com/avsolohub/codesk/actions/workflows/ci.yml)

Репозиторій: https://github.com/avsolohub/codesk · Дошка задач: https://github.com/users/avsolohub/projects/1 · Етапи: [Milestones](https://github.com/avsolohub/codesk/milestones)

Прототип кваліфікаційної роботи бакалавра «Веб-система бронювання коворкінг-просторів із керуванням робочими місцями».
Автор: Сологуб А. В., група 641п, ХАІ. Вимоги — специфікація з курсового проєкту «Аналіз вимог до ПЗ» (FR1–FR8, BRL-01…14).

## Можливості прототипу

| Функція (специфікація) | Реалізовано | Ендпоінт |
|---|---|---|
| FR1 Облік користувачів | реєстрація зі згодою, вхід (JWT), блокування після 5 невдалих спроб на 15 хв, ролі | `/api/auth/*`, `/api/me` |
| FR2 Локації та карта | список локацій з кількістю вільних місць, карта поверху зі статусами та фільтрами, заборона видалення місця з бронюваннями | `/api/locations`, `/api/locations/{id}/map` |
| FR3 Бронювання | крок 30 хв, мінімум 1 год (переговорна 30 хв), ≤ 30 днів наперед, атомарна перевірка перетинів, утримання на 10 хв, буфер 10 хв для переговорних, ліміти великих кімнат, лист очікування | `/api/bookings`, `/api/waitlist` |
| FR4 Оплата | розрахунок ціни зі знижкою та округленням до 1 коп., callback LiqPay з перевіркою підпису та ідемпотентністю | `/api/payments/liqpay/callback` |
| FR5 Чек-ін | QR-токен, вікно доступу −15 хв…кінець, автоматичне анулювання неявок | `/api/checkin` |
| FR7 Аналітика | панель адміністратора: завантаженість, бронювання й виручка за день | `/api/locations/{id}/dashboard` |
| FR8 Сповіщення | черга сповіщень (outbox) для підтверджень, скасувань, листа очікування | таблиця `notifications` |

Поза межами прототипу: реальні інтеграції LiqPay/Checkbox/Telegram/SMS (замінені заглушками), корпоративні клієнти (FR6), PDF/CSV-звіти.

## Архітектура

```mermaid
flowchart LR
  B[Браузер<br/>static/index.html] -->|REST/JSON| API[FastAPI<br/>app.api]
  AC[Контролер доступу] -->|QR| API
  LP[LiqPay] -->|callback| API
  API --> S[Сервіси<br/>app.services]
  S --> R[Бізнес-правила<br/>app.rules]
  S --> ORM[SQLAlchemy<br/>app.models]
  ORM --> DB[(PostgreSQL)]
```

Шари: **API** (валідація, автентифікація, OpenAPI) → **сервіси** (транзакції, сценарії) → **правила** (чисті функції без I/O) → **моделі** (ORM).
Правила винесено окремо, щоб їх можна було перевірити модульними тестами незалежно від БД.

## Модель даних

```mermaid
classDiagram
  User "1" --> "*" Booking
  Location "1" --> "*" Space
  Space "1" --> "*" Booking
  User "1" --> "*" WaitlistEntry
  User "1" --> "*" Notification
  class User { email; name; phone; role; failed_logins; locked_until }
  class Location { name; address; opens_at; closes_at }
  class Space { code; zone; type; capacity; hourly_price; x; y }
  class Booking { starts_at; ends_at; status; price; refund; qr_token; hold_expires_at }
```

Статуси бронювання: `pending` (утримання на час оплати) → `confirmed` → `checked_in`; або `cancelled` / `no_show`.

## Ключовий сценарій

```mermaid
sequenceDiagram
  actor C as Клієнт
  participant API
  participant DB
  participant LP as LiqPay
  C->>API: POST /api/bookings
  API->>DB: SELECT space FOR UPDATE, перевірка перетинів
  API-->>C: 201 pending (утримання 10 хв)
  LP->>API: callback (data, signature)
  API->>API: перевірка підпису
  API->>DB: status = confirmed, сповіщення
  C->>API: QR на вході → POST /api/checkin
  API-->>C: checked_in
```

## Запуск

```bash
docker compose up --build        # API + PostgreSQL, http://localhost:8000, документація http://localhost:8000/docs
```

Локально без Docker:

```bash
python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
python -m app.seed && uvicorn app.main:app --reload
```

Демо-адміністратор: `admin@codesk.ua` / `admin12345` (лише для локального стенду).

## Перевірка якості

```bash
ruff check app tests      # статичний аналіз
radon cc app -s -a        # цикломатична складність
pytest --cov=app          # 20 тестів, покриття ≈ 96 %
```

CI (GitHub Actions, `.github/workflows/ci.yml`): ruff → radon → pytest з покриттям → smoke-тест на PostgreSQL →
збірка Docker-образу, запуск `docker compose` і перевірка `/health` → збереження артефактів (звіти, образ).

## Обмеження

- Зовнішні сервіси (LiqPay, ПРРО Checkbox, Telegram, SMS) представлені заглушками; підпис LiqPay перевіряється за алгоритмом SI 1-02.
- Оновлення карти — опитування кожні 5 с (FR2-03), а не WebSocket.
- Часові поля зберігаються в UTC без часових поясів.
