ALTER TABLE machine ADD COLUMN IF NOT EXISTS healthcheck_enabled boolean NOT NULL DEFAULT true;
