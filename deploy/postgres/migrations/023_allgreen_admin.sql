-- Primary and backup duty officers. Each machine and each service has at most one primary
-- and any number of backups. Rows that existed before this migration become primary.

ALTER TABLE machine_duty ADD COLUMN IF NOT EXISTS role text NOT NULL DEFAULT 'primary';
ALTER TABLE service_duty ADD COLUMN IF NOT EXISTS role text NOT NULL DEFAULT 'primary';

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'machine_duty_role_check') THEN
        ALTER TABLE machine_duty ADD CONSTRAINT machine_duty_role_check CHECK (role IN ('primary', 'backup'));
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'service_duty_role_check') THEN
        ALTER TABLE service_duty ADD CONSTRAINT service_duty_role_check CHECK (role IN ('primary', 'backup'));
    END IF;
END $$;

-- Replace a single-column primary key with (ip, user_id) / (service_id, user_id).
DO $$
DECLARE
    pk record;
BEGIN
    FOR pk IN
        SELECT t.relname AS table_name, c.conname AS name
        FROM pg_constraint c
        JOIN pg_class t ON t.oid = c.conrelid
        WHERE c.contype = 'p'
          AND t.relname IN ('machine_duty', 'service_duty')
          AND array_length(c.conkey, 1) = 1
    LOOP
        EXECUTE format('ALTER TABLE %I DROP CONSTRAINT %I', pk.table_name, pk.name);
    END LOOP;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint c JOIN pg_class t ON t.oid = c.conrelid
        WHERE c.contype = 'p' AND t.relname = 'machine_duty'
    ) THEN
        ALTER TABLE machine_duty ADD CONSTRAINT machine_duty_pkey PRIMARY KEY (ip, user_id);
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint c JOIN pg_class t ON t.oid = c.conrelid
        WHERE c.contype = 'p' AND t.relname = 'service_duty'
    ) THEN
        ALTER TABLE service_duty ADD CONSTRAINT service_duty_pkey PRIMARY KEY (service_id, user_id);
    END IF;
END $$;

CREATE UNIQUE INDEX IF NOT EXISTS machine_duty_one_primary ON machine_duty (ip) WHERE role = 'primary';
CREATE UNIQUE INDEX IF NOT EXISTS service_duty_one_primary ON service_duty (service_id) WHERE role = 'primary';
CREATE INDEX IF NOT EXISTS machine_duty_user_idx ON machine_duty (user_id);
CREATE INDEX IF NOT EXISTS service_duty_user_idx ON service_duty (user_id);
