-- Kernel state: JSONB documents plus one append-only events table.
-- Applied by the database owner. The kernel connects as valor_kernel, which
-- may read and insert and nothing else. No foreign keys: a row names what it
-- belongs to by id inside its payload.

CREATE TABLE IF NOT EXISTS documents (
    kind       text        NOT NULL,
    id         text        NOT NULL,
    body       jsonb       NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (kind, id)
);

-- The ledger. Every model call and its charge, turn, stop, effect, and
-- approval is a row here, and a row is never changed.
CREATE TABLE IF NOT EXISTS events (
    id      bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    task_id text        NOT NULL,
    type    text        NOT NULL,
    payload jsonb       NOT NULL DEFAULT '{}'::jsonb,
    at      timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX IF NOT EXISTS events_task_idx ON events (task_id, id);
CREATE INDEX IF NOT EXISTS events_payload_gin ON events USING gin (payload jsonb_path_ops);

-- One open and one charge per gateway call, one of each effect row per
-- effect, an approval consumed by at most one intent, and one correction
-- per number. These make
-- every fold over the ledger total.
-- `gateway.reserved` is how ledgers written before 2026-10-03 opened a call.
-- The index replaced `events_one_call_row`, which covered only the legacy
-- open and the charge; migrate drops that one.
CREATE UNIQUE INDEX IF NOT EXISTS events_one_gateway_row
    ON events (type, (payload->>'call_id'))
    WHERE type IN ('gateway.opened', 'gateway.reserved', 'gateway.charged');
DROP INDEX IF EXISTS events_one_call_row;
CREATE UNIQUE INDEX IF NOT EXISTS events_one_effect_row
    ON events (type, (payload->>'effect_id'))
    WHERE type IN ('effect.held', 'effect.intent', 'effect.outcome', 'effect.refused');
DROP INDEX IF EXISTS events_approval_used_once;
CREATE UNIQUE INDEX IF NOT EXISTS events_one_correction_number
    ON events ((payload->>'number'))
    WHERE type = 'correction.recorded';
CREATE UNIQUE INDEX IF NOT EXISTS events_one_stop
    ON events (task_id) WHERE type = 'task.stopped';

CREATE OR REPLACE FUNCTION reject_mutation() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION '% is append-only: % refused', TG_TABLE_NAME, TG_OP;
END
$$;

-- CREATE OR REPLACE, not DROP and CREATE: DROP TRIGGER takes ACCESS
-- EXCLUSIVE on events, which queued behind the nightly backup's open read
-- and froze the ledger with pg_dump queued behind it (2026-12-10).
CREATE OR REPLACE TRIGGER events_append_only BEFORE UPDATE OR DELETE ON events
    FOR EACH ROW EXECUTE FUNCTION reject_mutation();
CREATE OR REPLACE TRIGGER events_no_truncate BEFORE TRUNCATE ON events
    FOR EACH STATEMENT EXECUTE FUNCTION reject_mutation();

-- Grants are the first lock, the triggers the second.
REVOKE ALL ON events, documents FROM PUBLIC;
GRANT SELECT, INSERT ON events TO valor_kernel;
GRANT SELECT, INSERT ON documents TO valor_kernel;

-- The state machine's rows (core/machine.py). One judge verdict per task;
-- one row of each turn type per turn; one grant per guard id, and one
-- grant per governance instance on a task. The verdict enum is a CHECK
-- constraint `db.migrate` adds from `machine.VERDICTS`.
CREATE UNIQUE INDEX IF NOT EXISTS events_one_judge
    ON events (task_id) WHERE type = 'judge.decided';
CREATE UNIQUE INDEX IF NOT EXISTS events_one_turn_row
    ON events (type, (payload->>'turn_id'))
    WHERE type IN ('turn.started', 'turn.ended', 'turn.collected', 'turn.reaped');
CREATE UNIQUE INDEX IF NOT EXISTS events_one_guard
    ON events ((payload->>'guard_id')) WHERE type = 'guard.granted';
CREATE UNIQUE INDEX IF NOT EXISTS events_one_instance_grant
    ON events (task_id, (payload->>'instance_id'))
    WHERE type = 'guard.granted' AND payload->>'instance_id' IS NOT NULL;

-- A routine's standing objective (core/routines.py): one live objective per
-- name and ceiling; a restart names the stopped one it replaces.
CREATE UNIQUE INDEX IF NOT EXISTS events_one_routine
    ON events ((payload->>'name'), (payload->>'ceiling'), (COALESCE(payload->>'replaces', '')))
    WHERE type = 'routine.registered';

-- The judgement port's rows (core/judgement.py): one outcome per judgement.
CREATE UNIQUE INDEX IF NOT EXISTS events_one_judgement
    ON events ((payload->>'judgement_id'))
    WHERE type IN ('judgement.answered', 'judgement.failed');

-- The resident kernel and the bridge port (docs/plans/m2-1-port.md). One
-- received row per message, one binding per received row, one notice per
-- thing a task owes Tom word of, one sent mark per notice, one release
-- request per effect. Sent messages are found by one index over a notice's
-- `sent` and a send outcome's `result.sent`.
CREATE UNIQUE INDEX IF NOT EXISTS events_one_message
    ON events (task_id, (payload->>'chat_id'), (payload->>'message_id'))
    WHERE type = 'message.received';
CREATE UNIQUE INDEX IF NOT EXISTS events_one_binding
    ON events ((payload->>'received_id')) WHERE type = 'message.bound';
-- The kernel's notices before 2026-11-01, which a bridge sent: nothing
-- writes them now; the index finds a reporter's old notice by its key
-- (`notices._made`). One report per reporter and key (`notices.request`).
CREATE UNIQUE INDEX IF NOT EXISTS events_one_notice
    ON events (task_id, (payload->>'about_key')) WHERE type = 'notice.requested';
DROP INDEX IF EXISTS events_one_notice_sent;
CREATE UNIQUE INDEX IF NOT EXISTS events_one_report
    ON events ((payload->>'from'), (payload->>'about_key')) WHERE type = 'child.reported' AND payload ? 'from';
-- One reaction per message and stage (`seen` 👀, then its `shape`), and one
-- result per reaction, so a second kernel or bridge writes nothing twice.
CREATE UNIQUE INDEX IF NOT EXISTS events_one_reaction
    ON events ((payload->>'received_id'), (payload->>'stage')) WHERE type = 'reaction.requested';
CREATE UNIQUE INDEX IF NOT EXISTS events_one_reaction_result
    ON events ((payload->>'reaction_id')) WHERE type IN ('reaction.placed', 'reaction.failed');
CREATE UNIQUE INDEX IF NOT EXISTS events_one_release
    ON events ((payload->>'effect_id')) WHERE type = 'release.requested';
CREATE INDEX IF NOT EXISTS events_sent_messages
    ON events USING gin ((COALESCE(payload->'sent', payload->'result'->'sent')))
    WHERE type IN ('notice.sent', 'effect.outcome');

-- Every insert notifies `valor_events` at commit, which wakes the kernel
-- and the bridges. It refuses nothing; `valor_stop` stays as it is.
CREATE OR REPLACE FUNCTION events_notify() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    PERFORM pg_notify('valor_events', json_build_object(
        'id', NEW.id, 'task_id', NEW.task_id, 'type', NEW.type)::text);
    RETURN NULL;
END
$$;
CREATE OR REPLACE TRIGGER events_notify AFTER INSERT ON events
    FOR EACH ROW EXECUTE FUNCTION events_notify();
