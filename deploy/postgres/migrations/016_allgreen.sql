-- One row per checklist step per calendar day. Later checks that day overwrite it.
CREATE TABLE IF NOT EXISTS checklist_run (
    service_name text NOT NULL,
    display_name text NOT NULL,
    checklist text NOT NULL,
    day date NOT NULL,
    title text NOT NULL,
    status text NOT NULL,
    started_at timestamp NULL,
    updated_at timestamp NOT NULL DEFAULT now(),
    PRIMARY KEY (service_name, checklist, day)
);

CREATE TABLE IF NOT EXISTS checklist_step (
    service_name text NOT NULL,
    checklist text NOT NULL,
    day date NOT NULL,
    step_name text NOT NULL,
    action text NOT NULL DEFAULT '',
    kind text NOT NULL DEFAULT 'calendar',
    expected_at text NOT NULL DEFAULT '',
    tolerance_min integer NOT NULL DEFAULT 0,
    gap_hours double precision NULL,
    schedule text NOT NULL DEFAULT '',
    due_weekday integer NOT NULL DEFAULT 0,
    due_day integer NOT NULL DEFAULT 1,
    due_month integer NOT NULL DEFAULT 1,
    actual_at timestamp NULL,
    result text NOT NULL DEFAULT '',
    status text NOT NULL,
    sort integer NOT NULL DEFAULT 0,
    PRIMARY KEY (service_name, checklist, day, step_name)
);
