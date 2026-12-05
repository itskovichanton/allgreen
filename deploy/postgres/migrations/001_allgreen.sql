-- Structure of the service database (database `paas` on the old server).
-- No rows. Idempotent: safe to run more than once.
-- healthcheck.time_treshold_min was an unbounded varchar there. The alert
-- code treats it as a number of minutes, so this column is an integer.

CREATE TABLE IF NOT EXISTS machine (
    ip character varying(255) PRIMARY KEY,
    name character varying(200),
    description character varying(500),
    env character varying,
    country character varying,
    agent_port integer NOT NULL DEFAULT 4001,
    agent_username character varying(200),
    agent_password character varying(500)
);

-- Each machine may expose the agent on its own port. 4001 is only the default.
ALTER TABLE machine ADD COLUMN IF NOT EXISTS agent_port integer NOT NULL DEFAULT 4001;
ALTER TABLE machine ADD COLUMN IF NOT EXISTS agent_username character varying(200);
ALTER TABLE machine ADD COLUMN IF NOT EXISTS agent_password character varying(500);

CREATE TABLE IF NOT EXISTS healthcheck (
    service_name character varying PRIMARY KEY,
    time timestamp without time zone NOT NULL,
    result character varying,
    disabled boolean,
    sentry_project_id integer,
    sentry_key character varying,
    time_treshold_min integer,
    ignore_by_substr character varying
);

CREATE TABLE IF NOT EXISTS machine_healthcheck (
    ip character varying PRIMARY KEY,
    time timestamp without time zone NOT NULL,
    result character varying
);

CREATE TABLE IF NOT EXISTS nodes (
    place character varying PRIMARY KEY,
    author integer NOT NULL,
    title character varying,
    env character varying
);
