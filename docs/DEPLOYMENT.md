# Развёртывание

Этот документ описывает порядок. Само развёртывание выполняется только после передачи доступов и отдельного разрешения. Сервер не должен находиться в России: так договорились в переписке с заказчиком.

## Сервер Ubuntu 24.04

```bash
sudo apt update
sudo apt install -y ca-certificates curl git
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker "$USER"
```

Откройте наружу только 22, 80 и 443. PostgreSQL и Redis остаются в сети Docker.

## Домен и сертификат

Пока своего домена нет, в `APP_DOMAIN` ставится имя, которое само указывает на IP сервера, например `baav.<ip>.sslip.io`. Сайт и Mini App открываются по `https://APP_DOMAIN`. Панель — по `https://APP_DOMAIN:8443`, на том же имени, чтобы один домен в BotFather подходил и к сайту, и к панели.

```bash
docker compose -f docker-compose.yml -f docker-compose.https.yml up -d
```

Caddy сам получает сертификат Let's Encrypt. Снаружи открыты 22, 80, 443 и 8443. PostgreSQL и Redis в интернет не публикуются.

Когда появится свой домен, замените `APP_DOMAIN`, `APP_PUBLIC_URL`, `ADMIN_PUBLIC_URL` и `API_DOMAIN`, пересоздайте контейнеры и укажите новое имя в BotFather командой `/setdomain`. В ЮKassa webhook должен смотреть на `https://<домен>/api/payments/yookassa/webhook`.

Файл `infrastructure/nginx/prod.conf` остаётся для схемы с тремя отдельными именами `app`, `admin` и `api` и сертификатом в `infrastructure/certs`. Этот каталог не коммитится. Пока сертификата нет, этот Nginx не запустится: конфиг сразу слушает 443.

## Первый запуск

```bash
git clone <repo> /opt/baav
cd /opt/baav
cp .env.example .env
# Заполнить BOT_TOKEN, JWT_SECRET, домены, пароль Postgres, ключи оплаты
docker compose -f docker-compose.prod.yml up -d --build
```

`APP_ENV=production` задан в production-файле. Пустой `JWT_SECRET` в этом режиме не даст процессу стартовать. Тестовая оплата недоступна.

В BotFather укажите домен Mini App и, для сайта, домен Login Widget. Webhook бот ставит сам, если заданы `API_DOMAIN`, `BOT_MODE=webhook` и `BOT_WEBHOOK_SECRET`. Перед этим процесс смотрит текущий webhook и снимает чужой, не удаляя очередь обновлений.

В ЮKassa webhook: `https://api.example.com/api/payments/yookassa/webhook`, событие `payment.succeeded` и `payment.canceled`.

Демонстрационные карточки на боевой базе не создаются. Добавьте материалы через панель.

## Обновление

```bash
cd /opt/baav
git fetch
git checkout <проверенный тег>
docker compose -f docker-compose.prod.yml up -d --build
```

Контейнер API применяет новые миграции до приёма запросов. Перед обновлением сделайте резервную копию.

## Откат

Верните предыдущий тег и снова выполните `docker compose up -d --build`. Откат миграции автоматически не выполняется: если ревизия необратима, восстанавливайте базу из копии, снятой до обновления.

## Резервные копии

Смотрите [BACKUP.md](BACKUP.md). Копия только на том же VPS не защищает от потери сервера.

## Проверка

`GET /api/health` должен вернуть `database: ok` и `redis: ok`. После этого проверьте вход, каталог и тестовый платёж на стороне ЮKassa или Stars. Готовность боевых платежей фиксируется отдельно, после реальной тестовой оплаты.
