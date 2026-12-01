-- Reboot machines from the Machines page. Granted to the built-in admin.

INSERT INTO dict_user_permission (name)
SELECT 'machine_operator'
WHERE NOT EXISTS (
    SELECT 1 FROM dict_user_permission d WHERE d.name = 'machine_operator'
);

INSERT INTO user_permission (user_id, permission_id)
SELECT u.id, p.id
FROM "user" u
JOIN dict_user_permission p ON p.name = 'machine_operator'
WHERE u.username = 'admin'
  AND u.deleted_at IS NULL
  AND NOT EXISTS (
      SELECT 1 FROM user_permission up
      WHERE up.user_id = u.id AND up.permission_id = p.id
  );
