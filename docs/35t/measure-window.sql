-- Item 35t: how far back the history window reaches, counted from stored rows.
-- Prints counts, lengths and dates only: no content column is ever selected.
-- Run read-only: sqlite3 -readonly <database> '.read measure-window.sql'
-- The window is the newest 60 messages, cut from the oldest end at 40,000 characters
-- (MAX_HISTORY and HISTORY_MAX_CHARS in config.py).

.headers on
.mode column

CREATE TEMP VIEW recent AS
SELECT user_id, id, role, created_at, length(content) AS len,
       row_number() OVER (PARTITION BY user_id ORDER BY id DESC) AS nth,
       sum(length(content)) OVER (PARTITION BY user_id ORDER BY id DESC) AS running
FROM messages WHERE is_active = 1;

SELECT '1. what the window holds today' AS measure;
SELECT user_id,
       sum(nth <= 60) AS by_count,
       sum(nth <= 60 AND running <= 40000) AS by_count_and_size,
       min(CASE WHEN nth <= 60 THEN date(created_at) END) AS reaches_by_count,
       min(CASE WHEN nth <= 60 AND running <= 40000 THEN date(created_at) END) AS reaches_in_fact,
       count(DISTINCT CASE WHEN nth <= 60 AND running <= 40000 THEN date(created_at) END) AS days_in_window
FROM recent GROUP BY user_id;

SELECT '2. message length by role' AS measure;
SELECT user_id, role,
       count(*) AS messages,
       round(avg(len)) AS avg_len,
       max(len) AS max_len,
       sum(len > 4000) AS over_4000
FROM recent GROUP BY user_id, role;

SELECT '3. messages per day with messages' AS measure;
SELECT user_id,
       count(DISTINCT date(created_at)) AS days,
       round(1.0 * count(*) / count(DISTINCT date(created_at)), 1) AS per_day,
       max(per_day_count) AS busiest_day
FROM recent
JOIN (SELECT user_id AS u, date(created_at) AS d, count(*) AS per_day_count
      FROM messages WHERE is_active = 1 GROUP BY u, d)
  ON u = user_id AND d = date(created_at)
GROUP BY user_id;

SELECT '4. size of the facts sent on every turn' AS measure;
SELECT user_id, count(*) AS active_facts, sum(length(content)) AS chars_every_turn
FROM facts WHERE is_active = 1 GROUP BY user_id;
