-- machine.country was the MBulak country code. It is a category now.
DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'machine' AND column_name = 'country'
    ) THEN
        ALTER TABLE machine RENAME COLUMN country TO category;
    END IF;
END $$;
