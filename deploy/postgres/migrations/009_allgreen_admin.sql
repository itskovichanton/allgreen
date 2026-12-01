-- Edit the team of a service: add and remove members, and create or delete users from that page.

INSERT INTO dict_user_permission (name)
SELECT 'edit_service_teams'
WHERE NOT EXISTS (
    SELECT 1 FROM dict_user_permission d WHERE d.name = 'edit_service_teams'
);

INSERT INTO user_permission (user_id, permission_id)
SELECT u.id, p.id
FROM "user" u
JOIN dict_user_permission p ON p.name = 'edit_service_teams'
WHERE u.username = 'admin'
  AND u.deleted_at IS NULL
  AND NOT EXISTS (
      SELECT 1 FROM user_permission up
      WHERE up.user_id = u.id AND up.permission_id = p.id
  );
