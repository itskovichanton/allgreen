-- Named links attached to a catalog service (a title and an http(s) URL).

CREATE TABLE IF NOT EXISTS service_link (
    id bigserial PRIMARY KEY,
    service_id bigint NOT NULL REFERENCES service(id) ON DELETE CASCADE,
    title varchar(200) NOT NULL,
    url varchar(2000) NOT NULL,
    position integer NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS service_link_service_position ON service_link (service_id, position);

INSERT INTO service_link (service_id, title, url, position)
SELECT s.id, v.title, v.url, v.position
FROM service s
JOIN (
    VALUES
        ('Source', 'https://github.com/itskovichanton/allgreen/tree/master/example', 0),
        ('Documentation', 'https://github.com/itskovichanton/allgreen/blob/master/example/README.md', 1),
        ('Discussion', 'https://t.me/allgreen', 2)
) AS v(title, url, position) ON true
WHERE s.name = 'example'
  AND NOT EXISTS (SELECT 1 FROM service_link WHERE service_id = s.id);
