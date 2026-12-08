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

Создайте A-записи `app`, `admin` и `api` на адрес сервера. Замените имена в `infrastructure/nginx/prod.conf`. Сертификат Let's Encrypt кладётся в `infrastructure/certs/fullchain.pem` и `privkey.pem`. Каталог сертификатов не коммитится.

Пока сертификата нет, внешний Nginx не запустится: конфиг сразу слушает 443. Для первого выпуска можно временно оставить только блок 80 и HTTP-01, затем вернуть TLS.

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
