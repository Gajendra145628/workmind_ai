-- One-time setup on a native PostgreSQL. Run as a superuser, e.g.:
--   psql -U postgres -h localhost -f scripts/db/setup-local.sql
-- Change the password for anything other than local development, and update .env to match.
CREATE ROLE workmind WITH LOGIN PASSWORD 'workmind';
CREATE DATABASE workmind OWNER workmind;
CREATE DATABASE workmind_test OWNER workmind;
