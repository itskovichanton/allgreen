-- Stand zone for checklist clocks. Expected times are wall time in this zone.
ALTER TABLE checklist_run ADD COLUMN IF NOT EXISTS timezone text;
