#!/usr/bin/env bash
set -euo pipefail
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<-SQL
  CREATE DATABASE voltai_test;
  CREATE DATABASE keycloak;
  \c voltai
  CREATE EXTENSION IF NOT EXISTS pgcrypto;
  \c voltai_test
  CREATE EXTENSION IF NOT EXISTS pgcrypto;
SQL
