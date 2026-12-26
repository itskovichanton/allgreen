-- Service card sync from each service's allgreen/info.yml.
-- info_synced_at is set after the first successful pull. Automatic sync skips a service once it is set.
-- Contacts and workgroups are people and chats outside Allgreen, not Team accounts.

ALTER TABLE service ADD COLUMN IF NOT EXISTS info_synced_at timestamptz;

CREATE TABLE IF NOT EXISTS service_contact (
    id bigserial PRIMARY KEY,
    service_id bigint NOT NULL REFERENCES service(id) ON DELETE CASCADE,
    name varchar(200) NOT NULL,
    description varchar(2000),
    telegram varchar(200),
    position integer NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS service_contact_service_position ON service_contact (service_id, position);

CREATE TABLE IF NOT EXISTS service_workgroup (
    id bigserial PRIMARY KEY,
    service_id bigint NOT NULL REFERENCES service(id) ON DELETE CASCADE,
    title varchar(200) NOT NULL,
    telegram varchar(200),
    position integer NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS service_workgroup_service_position ON service_workgroup (service_id, position);
