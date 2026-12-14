#!/usr/bin/env bash
set -euo pipefail

tarball=${1:?usage: release.sh <app.tar.gz> <site-address>}
site=${2:?usage: release.sh <app.tar.gz> <site-address>}

env_file=/etc/dhis2-health.env
touch "$env_file"
{ grep -v '^SITE_ADDRESS=' "$env_file" || true; echo "SITE_ADDRESS=$site"; } > "$env_file.new"
mv "$env_file.new" "$env_file"
chmod 600 "$env_file"

release=/opt/dhis2/releases/$(date -u +%Y%m%dT%H%M%SZ)
mkdir -p "$release"
tar -xzf "$tarball" -C "$release"
rm -f "$tarball"

bash "$release/deploy/server/prepare-host.sh"
chown -R dhis2:dhis2 "$release"
ln -sfn "$release" /opt/dhis2/app
ls -1dt /opt/dhis2/releases/* | tail -n +4 | xargs -r rm -rf

exec bash /opt/dhis2/app/deploy/server/install.sh
