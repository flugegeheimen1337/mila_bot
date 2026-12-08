# Резервные копии

`infrastructure/scripts/backup.sh` снимает PostgreSQL в формате custom и архив каталога файлов. Рядом пишется SHA256. Список архива проверяется через `pg_restore -l`. Файлы старше семи дней удаляются.

Переменные:

- `BACKUP_DIR` — каталог, по умолчанию `/var/backups/baav`.
- `PGHOST`, `PGUSER`, `PGDATABASE`.
- `STORAGE_PATH` — каталог загрузок.
- `BACKUP_RSYNC_TARGET` — если задан, копия сразу уходит на другой хост.

Без `BACKUP_RSYNC_TARGET` скрипт прямо пишет, что копия лежит только на этом сервере.

Пример cron, раз в сутки в 02:30 UTC:

```
30 2 * * * BACKUP_RSYNC_TARGET=backup@storage:/baav /opt/baav/infrastructure/scripts/backup.sh
```

Восстановление стирает текущую базу и поэтому требует `CONFIRM_RESTORE=yes`:

```bash
CONFIRM_RESTORE=yes ./infrastructure/scripts/restore.sh /var/backups/baav/db-20260101T020000Z.dump
```

Файлы возвращаются распаковкой архива `files-*.tar.gz` в каталог хранилища. Перед восстановлением остановите API, бота и воркер.
