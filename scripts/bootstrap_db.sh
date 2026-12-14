#!/usr/bin/env bash
# One-time setup, run by a PostgreSQL superuser: creates the warehouse database,
# an ETL role that owns it, and a read-only role for Superset.
# Reads names and passwords from .env. Safe to re-run.
set -euo pipefail
cd "$(dirname "$0")/.."
set -a; source .env; set +a

# Without PGADMIN_URL, connect as the current OS user over the local socket.
if [[ -n "${PGADMIN_URL:-}" ]]; then
  ADMIN_PSQL=(psql -v ON_ERROR_STOP=1 -X -q "$PGADMIN_URL")
else
  ADMIN_PSQL=(env -u PGHOST psql -v ON_ERROR_STOP=1 -X -q)
fi

"${ADMIN_PSQL[@]}" -d postgres \
  -v etl_user="$ETL_DB_USER" -v etl_pw="$ETL_DB_PASSWORD" \
  -v ro_user="$READER_DB_USER" -v ro_pw="$READER_DB_PASSWORD" \
  -v db="$WAREHOUSE_DB" <<'SQL'
SELECT format('CREATE ROLE %I LOGIN PASSWORD %L', :'etl_user', :'etl_pw')
 WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'etl_user') \gexec
SELECT format('ALTER ROLE %I PASSWORD %L', :'etl_user', :'etl_pw') \gexec
SELECT format('CREATE ROLE %I LOGIN PASSWORD %L', :'ro_user', :'ro_pw')
 WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'ro_user') \gexec
SELECT format('ALTER ROLE %I PASSWORD %L', :'ro_user', :'ro_pw') \gexec
SELECT format('CREATE DATABASE %I OWNER %I', :'db', :'etl_user')
 WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = :'db') \gexec
SQL

"${ADMIN_PSQL[@]}" -d "$WAREHOUSE_DB" \
  -v etl_user="$ETL_DB_USER" -v ro_user="$READER_DB_USER" -v db="$WAREHOUSE_DB" <<'SQL'
SELECT format('REVOKE ALL ON DATABASE %I FROM PUBLIC', :'db') \gexec
SELECT format('GRANT CONNECT ON DATABASE %I TO %I', :'db', :'ro_user') \gexec
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
-- Superset reads only the marts schema, which dbt creates as the ETL role.
SET ROLE :"etl_user";
CREATE SCHEMA IF NOT EXISTS marts;
SELECT format('GRANT USAGE ON SCHEMA marts TO %I', :'ro_user') \gexec
SELECT format('GRANT SELECT ON ALL TABLES IN SCHEMA marts TO %I', :'ro_user') \gexec
SELECT format('ALTER DEFAULT PRIVILEGES IN SCHEMA marts GRANT SELECT ON TABLES TO %I', :'ro_user') \gexec
RESET ROLE;
SQL
echo "Database $WAREHOUSE_DB ready (owner $ETL_DB_USER, read-only $READER_DB_USER)."
