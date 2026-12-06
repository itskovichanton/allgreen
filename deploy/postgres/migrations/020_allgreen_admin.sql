INSERT INTO dict_user_permission (name)
SELECT 'edit_link_nodes'
WHERE NOT EXISTS (
    SELECT 1 FROM dict_user_permission d WHERE d.name = 'edit_link_nodes'
);

INSERT INTO user_permission (user_id, permission_id)
SELECT u.id, p.id
FROM "user" u
CROSS JOIN dict_user_permission p
WHERE u.username = 'admin'
  AND u.deleted_at IS NULL
  AND p.name = 'edit_link_nodes'
  AND NOT EXISTS (
      SELECT 1 FROM user_permission up
      WHERE up.user_id = u.id AND up.permission_id = p.id
  );
