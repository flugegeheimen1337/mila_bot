# BAAV CASEBOOK

Профессиональная база знаний для мастеров микропигментации кожи головы. Один аккаунт, один баланс и одна библиотека работают в Telegram Mini App, на отдельном сайте и в административной панели.

## Что входит

- Telegram-бот с командами `/start`, `/help`, `/paysupport` и кнопкой открытия базы. Тексты правятся в панели.
- Mini App и самостоятельный сайт на React.
- Административная панель на русском языке.
- Общий API на FastAPI, PostgreSQL и Redis.
- Пакеты разборов, внутренний баланс и личная библиотека.
- Оплата: тестовый провайдер для разработки, Telegram Stars внутри Mini App, ЮKassa на сайте. Боевые ключи не требуются, чтобы запустить локальную копию.

## Локальный запуск без Docker

Нужны Python 3.12, Node.js 22, PostgreSQL 16 и Redis 7.

```bash
sudo -u postgres psql -c "CREATE USER baav WITH PASSWORD 'baav';" || true
sudo -u postgres psql -c "CREATE DATABASE baav OWNER baav;" || true
cp .env.example .env
cd backend
python3.12 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
alembic upgrade head
python -m app.seed
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

В другом терминале:

```bash
cd frontend && npm ci && npx vite --host 127.0.0.1 --port 5173
cd admin && npm ci && npx vite --host 127.0.0.1 --port 5174
```

Для входа в панель в `.env` задайте `ADMIN_DEV_PASSWORD`. Этот вход существует только при `APP_ENV=development`. Пользовательское приложение открывается по адресу http://127.0.0.1:5173, панель — по http://127.0.0.1:5174. Кнопка «Демо-вход» создаёт пользователя с Telegram ID `900000001`.

Демонстрационные данные: `python -m app.seed` из каталога `backend`. Скрипт отказывается работать, если `APP_ENV=production`.

## Запуск через Docker Compose

```bash
cp .env.example .env
# Задайте JWT_SECRET и ADMIN_DEV_PASSWORD
docker compose up --build
```

Сайт: http://127.0.0.1:8080. Панель: http://127.0.0.1:8081. PostgreSQL и Redis опубликованы только на `127.0.0.1`.

Миграции применяет контейнер API перед стартом. Бот без `BOT_TOKEN` ждёт и не падает. Воркер рассылает уведомления и закрывает просроченные пакеты.

## Проверки

```bash
cd backend && pytest
cd frontend && npm test && npm run build
cd admin && npm test && npm run build
```

## Документы

- [PROJECT_PLAN.md](PROJECT_PLAN.md) — этапы.
- [TECHNICAL_SPEC.md](TECHNICAL_SPEC.md) — как устроена система.
- [TASKS.md](TASKS.md) — что сделано и что ждёт данные заказчика.
- [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) — VPS, домен, HTTPS, обновление и откат.
- [docs/ADMIN_GUIDE.md](docs/ADMIN_GUIDE.md) — инструкция администратора.
- [docs/PAYMENTS.md](docs/PAYMENTS.md) — Stars, ЮKassa и тестовая оплата.
- [docs/OPEN_QUESTIONS.md](docs/OPEN_QUESTIONS.md) — вопросы, которые нельзя закрыть без заказчика.
