# Backup and restore (production VPS)

`narna-backup.timer` runs every day at 19:30 UTC (02:30 in Vietnam). It saves one folder in
`/root/backups/narna/auto/<UTC time>/`:

| File | Content |
|---|---|
| `db.dump` | the `uap_cloud` database (`pg_dump -Fc`) |
| `tenants.tar.gz` | the `narna_tenants` volume |
| `env` | the server `.env`. It holds `NANA_SHOP_SECRET_KEY`; without it the channel tokens in the database cannot be decrypted |
| `SHA256SUMS` | checksums |

Then it restores the database into a throwaway container to prove that the dump works. It keeps the last
7 days and one backup for each of the last 4 weeks. It makes no backup when the disk has less than 4 GB
to spare, and never deletes old backups before a new one is complete. Redis is not saved: it only holds
rate limits.

**These backups are on the same disk as the data.** They help against a bad deploy or a deleted record,
not against losing the server. Keep another copy outside it.

```bash
narna-backup status                      # list, age of the newest, free disk
narna-backup run                         # make one now, e.g. before a risky change
narna-backup test                        # test the restore of the newest
journalctl -u narna-backup.service       # log of the daily run
sudo bash /opt/narna/ops/backup/install.sh   # install or update
```

Settings (all optional) go in `/etc/narna-backup.conf`; the names are at the top of `ops/backup/narna-backup`.

When the backup or the restore test fails, `narna-backup-alert.service` sends a Telegram message. It needs
`NARNA_BACKUP_TELEGRAM_TOKEN` and `NARNA_BACKUP_TELEGRAM_CHAT_ID` in `/etc/narna-backup.conf` (root only, 0600).
Check it with `narna-backup alert "test"`.

## Restore

This replaces the live data. Make a fresh backup first, and read each step before running it.

```bash
narna-backup run
B=/root/backups/narna/auto/<UTC time>
(cd "$B" && sha256sum -c SHA256SUMS)
cd /opt/narna/web/deploy/selfhost
C="docker compose -f docker-compose.vps.yml --profile gateway"

$C stop api gateway sandbox

# 1. Database
docker exec selfhost-postgres-1 dropdb -U uap --force uap_cloud
docker exec selfhost-postgres-1 createdb -U uap uap_cloud
docker exec -i selfhost-postgres-1 pg_restore -U uap -d uap_cloud --exit-on-error --no-owner < "$B/db.dump"

# 2. Tenant files: the current ones are moved aside, not deleted
V=$(docker volume inspect -f '{{.Mountpoint}}' selfhost_narna_tenants)
mkdir "$V.before-restore" && find "$V" -mindepth 1 -maxdepth 1 -exec mv -t "$V.before-restore" {} +
tar -C "$V" --numeric-owner -xzpf "$B/tenants.tar.gz"

# 3. Settings, only when .env is lost (on a new server do this first)
# install -m 600 "$B/env" .env

$C up -d          # leave out "--profile gateway" when no Telegram bot is configured
curl -fsS http://127.0.0.1:8100/v1/health
```
