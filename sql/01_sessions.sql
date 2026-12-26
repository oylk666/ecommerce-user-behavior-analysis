-- Sessions: a pause longer than :gap_seconds between two events of a user starts a new session.
CREATE TABLE event_sessions AS
WITH marked AS (
    SELECT event_id,
           CASE
               WHEN ts - LAG(ts) OVER (PARTITION BY user_id ORDER BY event_id) <= :gap_seconds THEN 0
               ELSE 1
           END AS starts_session
    FROM events
)
SELECT event_id,
       SUM(starts_session) OVER (ORDER BY event_id) AS session_id
FROM marked;

-- An order is a session with at least one purchase: items paid for together count once.
CREATE TABLE sessions AS
SELECT s.session_id,
       MIN(e.user_id) AS user_id,
       MIN(e.ts)      AS start_ts,
       MIN(e.day_idx) AS day_idx,
       COUNT(*)       AS events,
       SUM(e.behavior_type = 'view')                 AS views,
       SUM(e.behavior_type IN ('cart', 'favorite'))  AS intents,
       SUM(e.behavior_type = 'purchase')             AS purchases,
       SUM(CASE WHEN e.behavior_type = 'purchase' THEN e.price END) AS revenue
FROM event_sessions s
JOIN events e USING (event_id)
GROUP BY s.session_id;

CREATE INDEX idx_sessions_user ON sessions (user_id);
