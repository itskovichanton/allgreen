-- healthcheck inserts were omitting NOT NULL columns and poisoning the session.
ALTER TABLE healthcheck ALTER COLUMN disabled SET DEFAULT false;
ALTER TABLE healthcheck ALTER COLUMN sentry_project_id SET DEFAULT 0;
ALTER TABLE healthcheck ALTER COLUMN time_treshold_min SET DEFAULT 0;
ALTER TABLE healthcheck ALTER COLUMN ignore_by_substr SET DEFAULT '';

UPDATE healthcheck SET disabled = false WHERE disabled IS NULL;
UPDATE healthcheck SET sentry_project_id = 0 WHERE sentry_project_id IS NULL;
UPDATE healthcheck SET time_treshold_min = 0 WHERE time_treshold_min IS NULL;
UPDATE healthcheck SET ignore_by_substr = '' WHERE ignore_by_substr IS NULL;

ALTER TABLE healthcheck ALTER COLUMN disabled SET NOT NULL;
ALTER TABLE healthcheck ALTER COLUMN sentry_project_id SET NOT NULL;
ALTER TABLE healthcheck ALTER COLUMN time_treshold_min SET NOT NULL;
ALTER TABLE healthcheck ALTER COLUMN ignore_by_substr SET NOT NULL;
