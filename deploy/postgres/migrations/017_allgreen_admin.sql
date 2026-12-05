-- Per-user IANA timezone for clocks and countdown. NULL = follow the browser.

ALTER TABLE "user" ADD COLUMN IF NOT EXISTS timezone varchar;
