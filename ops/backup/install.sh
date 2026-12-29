#!/usr/bin/env bash
# Install or update the daily backup on the VPS. Safe to run again.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
install -m 0755 "$here/narna-backup" /usr/local/sbin/narna-backup
install -m 0644 "$here/narna-backup.service" "$here/narna-backup.timer" \
  "$here/narna-backup-alert.service" /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now narna-backup.timer
