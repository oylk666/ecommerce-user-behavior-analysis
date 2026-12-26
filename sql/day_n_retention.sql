-- Of the users first seen at least n days before the end, how many were active exactly n days later?
-- Users first seen before :skip_days are left out: they are mostly old users, not new ones.
WITH RECURSIVE ages (n) AS (
    SELECT 1 UNION ALL SELECT n + 1 FROM ages WHERE n < :max_age
),
first_seen AS (
    SELECT user_id, MIN(day_idx) AS day0 FROM events GROUP BY user_id HAVING day0 >= :skip_days
),
active AS (
    SELECT DISTINCT user_id, day_idx FROM events
)
SELECT g.n               AS age,
       COUNT(f.user_id)  AS users,
       COUNT(a.user_id)  AS returned
FROM ages g
JOIN first_seen f ON f.day0 + g.n <= :last_day
LEFT JOIN active a ON a.user_id = f.user_id AND a.day_idx = f.day0 + g.n
GROUP BY g.n
ORDER BY g.n;
