-- Users grouped by the period of their first event, and how many were active again later.
-- A period is :period_days days, counted from the first day in the data.
WITH first_seen AS (
    SELECT user_id, MIN(day_idx) / :period_days AS cohort
    FROM events
    GROUP BY user_id
),
active AS (
    SELECT DISTINCT user_id, day_idx / :period_days AS period
    FROM events
)
SELECT f.cohort,
       a.period - f.cohort AS age,
       COUNT(*)            AS users
FROM first_seen f
JOIN active a USING (user_id)
GROUP BY f.cohort, age
ORDER BY f.cohort, age;
