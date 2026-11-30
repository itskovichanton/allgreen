-- Structure of the catalog database (database `paasadmin` on the old server).
-- Identity columns match the source (GENERATED ALWAYS AS IDENTITY).
-- The old service.cherkizon_service column is deploy_name.
-- Inserted rows: status id 1 (the user.status_id default; the mapper loads it),
-- the operator account admin, and every permission for that account.
-- The PIN is the psql variable admin_pin (compose passes ALLGREEN_ADMIN_PIN).
-- PIN login compares quick_access.pin as plain text and requires updated_at.

CREATE TABLE IF NOT EXISTS category (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name character varying NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS country (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name character varying NOT NULL UNIQUE,
    strid character varying UNIQUE
);

CREATE TABLE IF NOT EXISTS dict_user_permission (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name character varying NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS dict_user_status (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name character varying NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS "user" (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    username character varying NOT NULL UNIQUE,
    password character varying NOT NULL,
    email character varying NOT NULL UNIQUE,
    name character varying NOT NULL,
    created_at timestamp without time zone DEFAULT now(),
    deleted_at timestamp without time zone,
    additional_contact character varying UNIQUE,
    status_id integer NOT NULL DEFAULT 1,
    role character varying,
    telegram_username character varying UNIQUE
);

CREATE TABLE IF NOT EXISTS service (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name character varying NOT NULL UNIQUE,
    gitlab_url character varying NOT NULL UNIQUE,
    description character varying,
    gitlab_project_id integer NOT NULL UNIQUE,
    category_id integer NOT NULL,
    country_id integer,
    tags character varying,
    created_at date NOT NULL,
    title character varying NOT NULL UNIQUE,
    longread text,
    deploy_name character varying
);

CREATE TABLE IF NOT EXISTS audit (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    time timestamp without time zone NOT NULL DEFAULT now(),
    message character varying NOT NULL,
    hook character varying
);

CREATE TABLE IF NOT EXISTS quick_access (
    pin character varying NOT NULL,
    updated_at timestamp without time zone,
    user_id integer REFERENCES "user" (id)
);

CREATE TABLE IF NOT EXISTS user_permission (
    user_id integer NOT NULL,
    permission_id integer NOT NULL
);

CREATE TABLE IF NOT EXISTS user_service_roles (
    service_id integer,
    user_id integer,
    user_role character varying NOT NULL
);

CREATE TABLE IF NOT EXISTS user_machine_roles (
    ip character varying NOT NULL,
    user_id integer,
    user_role character varying NOT NULL
);

-- Peewee used to add this foreign key. The source database does not have it,
-- and the seed user does not require a status dictionary row.
ALTER TABLE "user" DROP CONSTRAINT IF EXISTS user_status_id_fkey;

INSERT INTO dict_user_status (id, name)
OVERRIDING SYSTEM VALUE
VALUES (1, 'active')
ON CONFLICT (id) DO NOTHING;

-- 003 drops password. A later run of this file must still create admin.
DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'user' AND column_name = 'password'
    ) THEN
        INSERT INTO "user" (username, password, email, name, role, telegram_username)
        VALUES ('admin', 'unused', 'admin@localhost', 'Admin', 'admin', 'admin')
        ON CONFLICT (username) DO NOTHING;
    ELSE
        INSERT INTO "user" (username, email, name, role, telegram_username)
        VALUES ('admin', 'admin@localhost', 'Admin', 'admin', 'admin')
        ON CONFLICT (username) DO NOTHING;
    END IF;
END $$;

INSERT INTO dict_user_permission (name)
SELECT v.name
FROM (VALUES
    ('read_service'),
    ('control_service'),
    ('read_deploys'),
    ('operate_deploys')
) AS v(name)
WHERE NOT EXISTS (
    SELECT 1 FROM dict_user_permission d WHERE d.name = v.name
);

INSERT INTO user_permission (user_id, permission_id)
SELECT u.id, p.id
FROM "user" u
CROSS JOIN dict_user_permission p
WHERE u.username = 'admin'
  AND NOT EXISTS (
      SELECT 1 FROM user_permission up
      WHERE up.user_id = u.id AND up.permission_id = p.id
  );

INSERT INTO quick_access (pin, updated_at, user_id)
SELECT :'admin_pin', now(), id
FROM "user"
WHERE username = 'admin'
  AND NOT EXISTS (
      SELECT 1
      FROM quick_access q
      JOIN "user" u ON u.id = q.user_id
      WHERE u.username = 'admin'
  );
