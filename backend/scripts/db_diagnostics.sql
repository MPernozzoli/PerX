-- PerX: diagnosi lock / saturazione pool su Postgres (Render). Solo lettura.
-- Uso: psql "$DATABASE_URL" -f backend/scripts/db_diagnostics.sql

-- 1. Connessioni per pool applicativo (application_name impostato da app/core/database.py)
SELECT application_name, state, count(*) AS conns,
       max(now() - state_change) AS max_in_state
FROM pg_stat_activity WHERE datname = current_database()
GROUP BY 1, 2 ORDER BY 1, 2;

-- 2. "idle in transaction": il sintomo di una sessione tenuta aperta durante I/O HTTP
SELECT pid, application_name, now() - xact_start AS xact_age,
       now() - state_change AS idle_for, left(query, 120) AS last_query
FROM pg_stat_activity
WHERE state IN ('idle in transaction', 'idle in transaction (aborted)')
ORDER BY xact_start;

-- 3. Chi blocca chi (pg_blocking_pids)
SELECT a.pid AS blocked_pid, a.application_name AS blocked_app,
       now() - a.query_start AS waiting_for,
       pg_blocking_pids(a.pid) AS blocked_by,
       left(a.query, 100) AS blocked_query
FROM pg_stat_activity a
WHERE cardinality(pg_blocking_pids(a.pid)) > 0;

-- 4. Lock sulla tabella mailboxes
SELECT l.pid, a.application_name, l.mode, l.granted,
       now() - a.xact_start AS xact_age, left(a.query, 100) AS query
FROM pg_locks l
JOIN pg_stat_activity a USING (pid)
WHERE l.relation = 'mailboxes'::regclass
ORDER BY l.granted, a.xact_start;

-- 5. Transazioni più lunghe di 10 s
SELECT pid, application_name, state, now() - xact_start AS xact_age, left(query, 100)
FROM pg_stat_activity
WHERE xact_start IS NOT NULL AND now() - xact_start > interval '10 seconds'
ORDER BY xact_start;

-- 6. Margine rispetto a max_connections
SELECT (SELECT count(*) FROM pg_stat_activity) AS in_use,
       current_setting('max_connections')::int AS max_connections;
