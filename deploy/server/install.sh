#!/usr/bin/env bash
set -euo pipefail

APP=/opt/dhis2/app
source /etc/dhis2-health.env
cd "$APP"

log() { echo "[dhis2-install] $*" >&2; }

secrets_from_ssm() {
  aws ssm get-parameters-by-path --region "$AWS_REGION" --path "$PARAM_PREFIX/" --with-decryption \
    --query 'Parameters[*].[Name,Value]' --output text \
    | while IFS=$'\t' read -r name value; do echo "${name##*/}=$value"; done
}

secrets_on_host() {
  local file=/etc/dhis2-health/secrets.env
  if [[ ! -f "$file" ]]; then
    log "generating secrets in $file"
    {
      for key in ETL_DB_PASSWORD READER_DB_PASSWORD PG_SUPERUSER_PASSWORD SUPERSET_ADMIN_PASSWORD; do
        echo "$key=$(tr -dc 'A-Za-z0-9' </dev/urandom | head -c 24)"
      done
      echo "SUPERSET_SECRET_KEY=$(tr -dc 'A-Za-z0-9' </dev/urandom | head -c 48)"
    } > "$file"
    chmod 600 "$file"
  fi
  cat "$file"
}

memory_profile() {
  local mem_mb
  mem_mb=$(awk '/MemTotal/ {print int($2/1024)}' /proc/meminfo)
  if (( mem_mb < 2048 )); then
    echo "PG_SHARED_BUFFERS=64MB"
    echo "SERVER_THREADS_AMOUNT=4"
    echo "GUNICORN_TIMEOUT=180"
  else
    echo "PG_SHARED_BUFFERS=256MB"
    echo "SERVER_THREADS_AMOUNT=20"
    echo "GUNICORN_TIMEOUT=120"
  fi
}

write_env() {
  local tmp
  tmp=$(mktemp)
  if [[ -n "${PARAM_PREFIX:-}" ]]; then
    secrets_from_ssm > "$tmp"
  else
    secrets_on_host > "$tmp"
  fi
  {
    cat "$tmp"
    # LLM keys for the assistant, delivered by the deploy script (never in git or the release tarball)
    if [[ -f /etc/dhis2-health/llm.env ]]; then cat /etc/dhis2-health/llm.env; fi
    echo "PGHOST=localhost"
    echo "PGADMIN_USER=postgres"
    echo "PGADMIN_PASSWORD=$(grep '^PG_SUPERUSER_PASSWORD=' "$tmp" | cut -d= -f2-)"
    echo "SITE_ADDRESS=$SITE_ADDRESS"
    memory_profile
    grep -v -E '^(#|$)' .env.example
  } | awk -F= '!seen[$1]++' > .env
  rm -f "$tmp"
  chmod 600 .env
  chown dhis2:dhis2 .env
}

wait_for() {
  local what=$1; shift
  for _ in $(seq 1 120); do
    if "$@" >/dev/null 2>&1; then return 0; fi
    sleep 5
  done
  log "timed out waiting for $what"
  return 1
}

log "writing .env"
write_env

log "starting PostgreSQL, Superset and Caddy"
docker compose -f deploy/server/compose.yml --env-file .env up -d --build
# Bind mounts resolve the /opt/dhis2/app symlink when a container starts, so running containers
# keep reading files from the previous release. Restart the two that mount release files.
docker restart dhis2-caddy dhis2-mch-superset >/dev/null

wait_for "PostgreSQL" docker exec dhis2-postgres pg_isready -h 127.0.0.1 -U postgres

log "creating database and roles"
./scripts/bootstrap_db.sh

log "installing Python dependencies and running the pipeline"
sudo -u dhis2 -H bash -c 'cd /opt/dhis2/app && uv sync --frozen --group assistant'
if ! sudo -u dhis2 -H bash -c 'cd /opt/dhis2/app && make pipeline'; then
  # A source outage shouldn't block a deploy when there is already data to serve; the nightly run catches up.
  rows=$(sudo -u dhis2 -H bash -c 'cd /opt/dhis2/app && set -a && . ./.env && set +a &&
    PGUSER=$PGADMIN_USER PGPASSWORD=$PGADMIN_PASSWORD psql -d "$WAREHOUSE_DB" -Atc \
    "select count(*) from marts.fct_indicator_12m"' 2>/dev/null || echo 0)
  if [[ "${rows:-0}" -gt 0 ]]; then
    log "WARNING: the pipeline failed (is the DHIS2 source down?); continuing with the existing $rows rows"
  else
    log "the pipeline failed and the warehouse is empty: nothing to serve"
    exit 1
  fi
fi

log "building the assistant's search index"
sudo -u dhis2 -H bash -c 'cd /opt/dhis2/app && make assistant-index'

wait_for "Superset" curl -fsS http://127.0.0.1:8089/health

log "building the dashboard and opening it to the public role"
sudo -u dhis2 -H bash -c 'cd /opt/dhis2/app && make dashboard'
docker exec dhis2-mch-superset python /app/grant_public_access.py

log "scheduling the nightly pipeline"
install -m 644 deploy/server/dhis2-pipeline.service /etc/systemd/system/dhis2-pipeline.service
install -m 644 deploy/server/dhis2-pipeline.timer /etc/systemd/system/dhis2-pipeline.timer
systemctl daemon-reload
systemctl enable --now dhis2-pipeline.timer

if grep -qE '^(GEMINI|GROQ)_API_KEY=.+' .env; then
  log "starting the assistant at /ask/"
  install -m 644 deploy/server/dhis2-assistant.service /etc/systemd/system/dhis2-assistant.service
  systemctl daemon-reload
  systemctl enable dhis2-assistant.service
  systemctl restart dhis2-assistant.service
  wait_for "the assistant" curl -fsS http://127.0.0.1:8090/health
else
  log "no GEMINI_API_KEY or GROQ_API_KEY: the assistant is not started"
fi

log "done: https://$SITE_ADDRESS/superset/dashboard/dhis2-health/ and https://$SITE_ADDRESS/ask/"
