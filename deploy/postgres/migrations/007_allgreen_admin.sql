-- Permission to open a service admin UI (username + PIN against adminapi).

INSERT INTO dict_user_permission (name)
SELECT 'service_adminui'
WHERE NOT EXISTS (
    SELECT 1 FROM dict_user_permission d WHERE d.name = 'service_adminui'
);

INSERT INTO user_permission (user_id, permission_id)
SELECT u.id, p.id
FROM "user" u
JOIN dict_user_permission p ON p.name = 'service_adminui'
WHERE u.username = 'admin'
  AND u.deleted_at IS NULL
  AND NOT EXISTS (
      SELECT 1 FROM user_permission up
      WHERE up.user_id = u.id AND up.permission_id = p.id
  );
