#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
set -a; source .env; set +a

if [[ -n "${PGADMIN_USER:-}" ]]; then
  ADMIN_PSQL=(env PGUSER="$PGADMIN_USER" PGPASSWORD="${PGADMIN_PASSWORD:-}" psql -v ON_ERROR_STOP=1 -X -q -h "${PGHOST:-localhost}" -p "${PGPORT:-5432}")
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
SET ROLE :"etl_user";
CREATE SCHEMA IF NOT EXISTS marts;
SELECT format('GRANT USAGE ON SCHEMA marts TO %I', :'ro_user') \gexec
SELECT format('GRANT SELECT ON ALL TABLES IN SCHEMA marts TO %I', :'ro_user') \gexec
SELECT format('ALTER DEFAULT PRIVILEGES IN SCHEMA marts GRANT SELECT ON TABLES TO %I', :'ro_user') \gexec
CREATE SCHEMA IF NOT EXISTS assistant;
SELECT format('GRANT USAGE ON SCHEMA assistant TO %I', :'ro_user') \gexec
SELECT format('GRANT SELECT ON ALL TABLES IN SCHEMA assistant TO %I', :'ro_user') \gexec
SELECT format('ALTER DEFAULT PRIVILEGES IN SCHEMA assistant GRANT SELECT ON TABLES TO %I', :'ro_user') \gexec
RESET ROLE;
SQL
echo "Database $WAREHOUSE_DB ready (owner $ETL_DB_USER, read-only $READER_DB_USER)."
