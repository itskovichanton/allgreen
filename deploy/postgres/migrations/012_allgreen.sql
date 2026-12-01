-- Defaults for the service health worker. The Settings page writes the live values here.

CREATE TABLE IF NOT EXISTS runtime_setting (
    key varchar PRIMARY KEY,
    value text NOT NULL
);
