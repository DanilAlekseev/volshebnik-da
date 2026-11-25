#!/bin/sh
# Root-only final installation of the already tested local origin, without DNS changes.
set -eu
if [ "$(id -u)" -ne 0 ]; then
    printf '%s\n' 'Run this installer with sudo; the application itself runs as danil.' >&2
    exit 1
fi
VOLSH_ROOT=/home/danil/volshebnik_da
VOLSH_UID=$(id -u danil)
# Stop only this project's user services before handing them to the system manager.
runuser -u danil -- env XDG_RUNTIME_DIR="/run/user/$VOLSH_UID" systemctl --user disable --now volshebnik-web.service volshebnik-db.service volshebnik-mail.timer volshebnik-backup.timer
for VOLSH_UNIT in volshebnik-db.service volshebnik-web.service volshebnik-mail.service volshebnik-backup.service; do
    sed -e '/^\[Service\]/a User=danil\nGroup=danil' -e 's/WantedBy=default.target/WantedBy=multi-user.target/' "$VOLSH_ROOT/deploy/$VOLSH_UNIT" > "/etc/systemd/system/$VOLSH_UNIT"
done
install -m 644 "$VOLSH_ROOT/deploy/volshebnik-mail.timer" "$VOLSH_ROOT/deploy/volshebnik-backup.timer" /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now volshebnik-db.service volshebnik-web.service volshebnik-mail.timer volshebnik-backup.timer
install -m 644 "$VOLSH_ROOT/deploy/volshebnik-origin.nginx" /etc/nginx/sites-available/volshebnik-origin
ln -sfn /etc/nginx/sites-available/volshebnik-origin /etc/nginx/sites-enabled/volshebnik-origin
nginx -t
systemctl reload nginx
printf '%s\n' 'Installed local origin at 127.0.0.1:18162. Domain/DNS/tunnel were not changed.'
