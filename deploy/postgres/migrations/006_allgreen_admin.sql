-- Service catalog: a repository URL, no GitLab project id, and tags as a string array.

DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'service' AND column_name = 'gitlab_url'
    ) THEN
        ALTER TABLE service RENAME COLUMN gitlab_url TO repo_url;
    END IF;

    IF EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'service' AND column_name = 'gitlab_project_id'
    ) THEN
        ALTER TABLE service DROP COLUMN gitlab_project_id;
    END IF;

    IF EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'service' AND column_name = 'tags'
          AND data_type <> 'ARRAY'
    ) THEN
        ALTER TABLE service
            ALTER COLUMN tags TYPE text[]
            USING CASE
                WHEN tags IS NULL OR btrim(tags) = '' THEN ARRAY[]::text[]
                ELSE string_to_array(tags, ',')
            END;
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS service_tags_gin ON service USING gin (tags);

INSERT INTO service_group (name)
VALUES ('Examples')
ON CONFLICT (name) DO NOTHING;

INSERT INTO category (name, strid)
VALUES ('Example', 'ex')
ON CONFLICT (name) DO NOTHING;

INSERT INTO service (
    name, title, description, repo_url, deploy_name, created_at, group_id, category_id, tags, longread
)
SELECT
    'example',
    'Example',
    'A small Python service that shows how to write a service for Allgreen.',
    'https://github.com/itskovichanton/allgreen/tree/master/example',
    'example',
    CURRENT_DATE,
    g.id,
    c.id,
    ARRAY['example', 'python', 'counter'],
    'Read example/README.md. Start and stop the counter, then open /healthcheck.'
FROM service_group g
JOIN category c ON c.strid = 'ex'
WHERE g.name = 'Examples'
  AND NOT EXISTS (SELECT 1 FROM service WHERE name = 'example');

INSERT INTO user_service_roles (service_id, user_id, user_role)
SELECT s.id, u.id, 'admin'
FROM service s
JOIN "user" u ON u.username = 'admin' AND u.deleted_at IS NULL
WHERE s.name = 'example'
  AND NOT EXISTS (
      SELECT 1 FROM user_service_roles r
      WHERE r.service_id = s.id AND r.user_id = u.id AND r.user_role = 'admin'
  );

INSERT INTO user_permission (user_id, permission_id)
SELECT u.id, p.id
FROM "user" u
CROSS JOIN dict_user_permission p
WHERE u.username = 'admin'
  AND u.deleted_at IS NULL
  AND NOT EXISTS (
      SELECT 1 FROM user_permission up
      WHERE up.user_id = u.id AND up.permission_id = p.id
  );
