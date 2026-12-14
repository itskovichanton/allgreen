-- One duty officer per machine, and the two permissions that control the card icon.

CREATE TABLE IF NOT EXISTS machine_duty (
    ip varchar(255) PRIMARY KEY,
    user_id integer NOT NULL,
    assigned_by integer,
    assigned_at timestamp
);

CREATE TABLE IF NOT EXISTS machine_duty_log (
    id serial PRIMARY KEY,
    ip varchar(255) NOT NULL,
    user_id integer,
    actor_id integer,
    text text NOT NULL,
    created_at timestamp
);

CREATE INDEX IF NOT EXISTS machine_duty_log_ip_idx ON machine_duty_log (ip);

INSERT INTO dict_user_permission (name)
SELECT 'take_machine_duty'
WHERE NOT EXISTS (
    SELECT 1 FROM dict_user_permission d WHERE d.name = 'take_machine_duty'
);

INSERT INTO dict_user_permission (name)
SELECT 'assign_machine_duty'
WHERE NOT EXISTS (
    SELECT 1 FROM dict_user_permission d WHERE d.name = 'assign_machine_duty'
);

INSERT INTO user_permission (user_id, permission_id)
SELECT u.id, p.id
FROM "user" u
JOIN dict_user_permission p ON p.name IN ('take_machine_duty', 'assign_machine_duty')
WHERE u.username = 'admin'
  AND u.deleted_at IS NULL
  AND NOT EXISTS (
      SELECT 1 FROM user_permission up
      WHERE up.user_id = u.id AND up.permission_id = p.id
  );
