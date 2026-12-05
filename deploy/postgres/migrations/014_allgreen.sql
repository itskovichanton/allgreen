-- Per-machine agent Basic Auth. Empty values fall back to serviceapi agent.* config.
ALTER TABLE machine ADD COLUMN IF NOT EXISTS agent_username character varying(200);
ALTER TABLE machine ADD COLUMN IF NOT EXISTS agent_password character varying(500);
