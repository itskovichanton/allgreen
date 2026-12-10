-- A null tolerance means the step has none of its own, so the platform
-- uses "A step is late after (minutes)". Zeros written before this column
-- carried a real value are cleared once, while the column is still required.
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
    UPDATE checklist_step SET tolerance_min = NULL WHERE tolerance_min = 0;
    ALTER TABLE checklist_step ALTER COLUMN tolerance_min DROP NOT NULL;
    ALTER TABLE checklist_step ALTER COLUMN tolerance_min DROP DEFAULT;
  END IF;
END $$;
