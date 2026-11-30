-- Sign-in is the PIN in quick_access. The password column is unused.
ALTER TABLE "user" DROP COLUMN IF EXISTS password;

-- Private chat the bot uses to deliver a PIN. Empty until the person messages the bot.
ALTER TABLE "user" ADD COLUMN IF NOT EXISTS telegram_chat_id bigint;

INSERT INTO dict_user_permission (name)
SELECT v.name
FROM (VALUES
    ('service_actions'),
    ('user_read'),
    ('user_cu'),
    ('user_delete'),
    ('read_health'),
    ('links_health')
) AS v(name)
WHERE NOT EXISTS (
    SELECT 1 FROM dict_user_permission d WHERE d.name = v.name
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
