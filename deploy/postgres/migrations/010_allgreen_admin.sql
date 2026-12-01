-- Round avatars stored in S3. avatar_key is the object name; empty means no picture.

ALTER TABLE "user" ADD COLUMN IF NOT EXISTS avatar_key varchar;

INSERT INTO dict_user_permission (name)
SELECT 'avatar_set_others'
WHERE NOT EXISTS (
    SELECT 1 FROM dict_user_permission d WHERE d.name = 'avatar_set_others'
);

INSERT INTO user_permission (user_id, permission_id)
SELECT u.id, p.id
FROM "user" u
JOIN dict_user_permission p ON p.name = 'avatar_set_others'
WHERE u.username = 'admin'
  AND u.deleted_at IS NULL
  AND NOT EXISTS (
      SELECT 1 FROM user_permission up
      WHERE up.user_id = u.id AND up.permission_id = p.id
  );
