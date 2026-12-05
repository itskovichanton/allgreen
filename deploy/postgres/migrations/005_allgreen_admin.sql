-- The catalog already had a `category` table (a service group: name only).
-- The MBulak `country` table (name + strid) takes the name category.
-- The previous category table becomes service_group.
DO $$
BEGIN
    -- The old category table has no strid. After the rename, category is the
    -- former country table and does have strid, so this does not run again.
    IF EXISTS (
        SELECT 1 FROM information_schema.tables
        WHERE table_schema = 'public' AND table_name = 'category'
    ) AND EXISTS (
        SELECT 1 FROM information_schema.tables
        WHERE table_schema = 'public' AND table_name = 'country'
    ) AND NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'category' AND column_name = 'strid'
    ) AND NOT EXISTS (
        SELECT 1 FROM information_schema.tables
        WHERE table_schema = 'public' AND table_name = 'service_group'
    ) THEN
        ALTER TABLE category RENAME TO service_group;
        ALTER TABLE service RENAME COLUMN category_id TO group_id;
    END IF;

    IF EXISTS (
        SELECT 1 FROM information_schema.tables
        WHERE table_schema = 'public' AND table_name = 'country'
    ) AND NOT EXISTS (
        SELECT 1 FROM information_schema.tables
        WHERE table_schema = 'public' AND table_name = 'category'
    ) THEN
        ALTER TABLE country RENAME TO category;
    END IF;

    -- 002 creates country on every later run because the rename removed it.
    -- Drop that empty copy. Keep it when it has rows.
    -- The count has to be its own statement: Postgres plans every subquery in
    -- the IF condition, so "SELECT count(*) FROM country" fails when the
    -- rename above already removed the table.
    IF EXISTS (
        SELECT 1 FROM information_schema.tables
        WHERE table_schema = 'public' AND table_name = 'country'
    ) AND EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'category' AND column_name = 'strid'
    ) THEN
        IF (SELECT count(*) FROM country) = 0 THEN
            DROP TABLE country;
        END IF;
    END IF;

    IF EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'service' AND column_name = 'country_id'
    ) THEN
        ALTER TABLE service RENAME COLUMN country_id TO category_id;
    END IF;
END $$;
