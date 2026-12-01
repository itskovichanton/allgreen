-- Edit the service page (title, description, repository, tags, longread).
INSERT INTO dict_user_permission (name)
SELECT 'service_edit'
WHERE NOT EXISTS (
    SELECT 1 FROM dict_user_permission d WHERE d.name = 'service_edit'
);

INSERT INTO user_permission (user_id, permission_id)
SELECT u.id, p.id
FROM "user" u
JOIN dict_user_permission p ON p.name = 'service_edit'
WHERE u.username = 'admin'
  AND u.deleted_at IS NULL
  AND NOT EXISTS (
      SELECT 1 FROM user_permission up
      WHERE up.user_id = u.id AND up.permission_id = p.id
  );

UPDATE service
SET longread = $example_longread$
# Example

A small Python service that shows how a service joins Allgreen: a counter, a healthcheck, and a way to ask the platform to restart it.

> The counter is the heartbeat. If it stops, the healthcheck says so. If the service asks to be restarted, the agent does it.

## What it does

1. Counts from 1 to 100, then starts again, one step every 10 seconds.
2. Publishes a moment when the counter has not moved for 10 seconds.
3. Alternates a custom check: **5 minutes warning**, then **5 minutes healthy**.
4. `POST /killme` makes the next healthcheck fail, so Allgreen restarts the container.

The source lives in [example/](https://github.com/itskovichanton/allgreen/tree/master/example).

## Endpoints

| Method | Path | What it does |
| --- | --- | --- |
| `GET` | `/healthcheck` | Platform probe. `passed: false` asks for a restart |
| `POST` | `/counter/start` | Start the loop |
| `POST` | `/counter/stop` | Stop the loop. The moment goes overdue |
| `POST` | `/killme` | Optional JSON `{"msg":"..."}`. Next probe fails with that text |
| `GET` | `/` | Service admin UI: Start and Stop |

## How the pieces fit

```mermaid
classDiagram
    class Application {
        +Server server
        +Counter counter
        +Pulse pulse
    }
    class Counter {
        +start()
        +stop()
        -value 1..100
        -tick every 10s
    }
    class Pulse {
        +example_pulse() bool
        +ask_restart(msg)
    }
    class HealthCheck {
        +GET /healthcheck
        +moments
        +example_pulse
    }
    Application --> Counter : owns
    Application --> Pulse : owns
    HealthCheck --> Counter : reads the moment
    HealthCheck --> Pulse : runs the check
```

A warning stays a warning. A failed check is the only thing that restarts the container.

```mermaid
sequenceDiagram
    actor Operator
    participant API as Example
    participant Pulse
    participant Agent as Allgreen agent
    Operator->>API: POST /killme
    API->>Pulse: remember the message
    Agent->>API: GET /healthcheck
    API-->>Agent: passed false, the message
    Agent->>Agent: docker restart
```

## A picture of the mesh

The service, the healthcheck, and the agent turn together. The drawing below is the vocabulary of that mesh: pitch circle, line of action, addendum, dedendum.

![Basic gear geometry. A pinion above a gear, with pitch circles, the line of action, and the tooth names.](/media/basic-gear-geometry.png)

*Fig. 2-1. Capital letters are the larger gear. Lower case letters are the pinion.*

## Try it

```bash
curl -s http://127.0.0.1:8090/healthcheck
curl -s -X POST http://127.0.0.1:8090/counter/start
curl -s -X POST http://127.0.0.1:8090/killme
```

~~The old demo signed in with a planted password.~~ Sign-in is the Allgreen PIN, and only an account with `service_adminui` gets into this page.
$example_longread$
WHERE name = 'example'
  AND (
      longread IS NULL
      OR btrim(longread) = ''
      OR longread = 'Read example/README.md. Start and stop the counter, then open /healthcheck.'
  );
