-- One row per event. event_id follows (user_id, time), so for one user a larger event_id is later.
-- ts is the local time as seconds since 1970; datetime(ts, 'unixepoch') shows it as text.
CREATE TABLE events (
    event_id      INTEGER PRIMARY KEY,
    user_id       NOT NULL,
    item_id       NOT NULL,
    category_id   TEXT NOT NULL,
    behavior_type TEXT NOT NULL CHECK (behavior_type IN ('view', 'favorite', 'cart', 'purchase')),
    ts            INTEGER NOT NULL,
    day_idx       INTEGER NOT NULL,  -- days since the first day in the data
    weekday       INTEGER NOT NULL,  -- 0 = Monday
    hour          INTEGER NOT NULL,
    price         REAL
);
