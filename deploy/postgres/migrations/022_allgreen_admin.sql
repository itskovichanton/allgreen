-- One duty officer per service. People who can already take machine duty can take service duty too.

CREATE TABLE IF NOT EXISTS service_duty (
    service_id bigint PRIMARY KEY,
    user_id integer NOT NULL,
    assigned_by integer,
    assigned_at timestamp
);

INSERT INTO dict_user_permission (name)
SELECT 'take_service_duty'
WHERE NOT EXISTS (
    SELECT 1 FROM dict_user_permission d WHERE d.name = 'take_service_duty'
);

INSERT INTO dict_user_permission (name)
SELECT 'assign_service_duty'
WHERE NOT EXISTS (
    SELECT 1 FROM dict_user_permission d WHERE d.name = 'assign_service_duty'
);

INSERT INTO user_permission (user_id, permission_id)
SELECT src.user_id, fresh.id
FROM user_permission src
JOIN dict_user_permission old ON old.id = src.permission_id AND old.name = 'take_machine_duty'
JOIN dict_user_permission fresh ON fresh.name = 'take_service_duty'
WHERE NOT EXISTS (
    SELECT 1 FROM user_permission up
    WHERE up.user_id = src.user_id AND up.permission_id = fresh.id
);

INSERT INTO user_permission (user_id, permission_id)
SELECT src.user_id, fresh.id
FROM user_permission src
JOIN dict_user_permission old ON old.id = src.permission_id AND old.name = 'assign_machine_duty'
JOIN dict_user_permission fresh ON fresh.name = 'assign_service_duty'
WHERE NOT EXISTS (
    SELECT 1 FROM user_permission up
    WHERE up.user_id = src.user_id AND up.permission_id = fresh.id
);

INSERT INTO user_permission (user_id, permission_id)
SELECT u.id, p.id
FROM "user" u
JOIN dict_user_permission p ON p.name IN ('take_service_duty', 'assign_service_duty')
WHERE u.username = 'admin'
  AND u.deleted_at IS NULL
  AND NOT EXISTS (
      SELECT 1 FROM user_permission up
      WHERE up.user_id = u.id AND up.permission_id = p.id
  );
