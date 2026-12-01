-- Health cards store the agent and service reports. varchar(255) rejected them
-- and left the worker transaction aborted, so later checks never published cards.
ALTER TABLE machine_healthcheck ALTER COLUMN result TYPE text;
ALTER TABLE healthcheck ALTER COLUMN result TYPE text;
