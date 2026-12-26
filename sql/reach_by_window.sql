-- The old headline: users who ever bought / users who ever viewed.
-- It has no order, no item and no time limit, so it grows with the number of days observed.
WITH windows (days) AS (
    VALUES (1), (3), (7), (14), (30), (45), (60), (75), (90), (120), (180), (365)
),
wanted AS (
    SELECT days FROM windows WHERE days < :span_days * 0.9
    UNION
    SELECT :span_days
)
SELECT w.days,
       COUNT(DISTINCT CASE WHEN e.behavior_type = 'view' THEN e.user_id END)     AS viewers,
       COUNT(DISTINCT CASE WHEN e.behavior_type = 'purchase' THEN e.user_id END) AS buyers
FROM wanted w
JOIN events e ON e.day_idx < w.days
GROUP BY w.days
ORDER BY w.days;
