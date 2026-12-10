-- A null tolerance means the step has none of its own, so the platform
-- uses "A step is late after (minutes)". The column has to accept null
-- before the old placeholder zeros can be cleared. The check runs once.
DO $$
BEGIN
  IF EXISTS (
    SELECT 1
    FROM information_schema.columns
    WHERE table_schema = 'public'
      AND table_name = 'checklist_step'
      AND column_name = 'tolerance_min'
      AND is_nullable = 'NO'
  ) THEN
    ALTER TABLE checklist_step ALTER COLUMN tolerance_min DROP NOT NULL;
    ALTER TABLE checklist_step ALTER COLUMN tolerance_min DROP DEFAULT;
    UPDATE checklist_step SET tolerance_min = NULL WHERE tolerance_min = 0;
  END IF;
END $$;
