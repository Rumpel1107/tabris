-- Item 35t: how much the distillation rewrites and retires, counted from stored rows.
-- Prints counts, lengths and dates only: no content column is ever selected.
-- Run read-only: sqlite3 -readonly <database> '.read measure.sql'
-- A "replacement" is a fact created within 10 seconds of another fact of the same user
-- being retired, which is how one distillation pass writes a merge.

.headers on
.mode column

CREATE TEMP VIEW pair AS
SELECT old.id AS old_id, new.id AS new_id, old.user_id AS user_id,
       length(old.content) AS old_len, length(new.content) AS new_len
FROM facts old
JOIN facts new
  ON new.user_id = old.user_id
 AND new.id <> old.id
 AND old.retired_at IS NOT NULL
 AND abs(julianday(new.created_at) - julianday(old.retired_at)) * 86400 <= 10;

SELECT '1. facts per user' AS measure;
SELECT user_id,
       count(*) AS ever,
       sum(is_active) AS active,
       sum(is_active = 0) AS retired,
       sum(is_active = 0 AND retired_at IS NULL) AS retired_undated,
       min(date(created_at)) AS first_fact,
       max(date(created_at)) AS last_fact
FROM facts GROUP BY user_id;

SELECT '2. facts created and retired per week' AS measure;
SELECT week, sum(created) AS created, sum(retired) AS retired FROM (
    SELECT strftime('%Y-W%W', created_at) AS week, 1 AS created, 0 AS retired FROM facts
    UNION ALL
    SELECT strftime('%Y-W%W', retired_at), 0, 1 FROM facts WHERE retired_at IS NOT NULL
) GROUP BY week ORDER BY week;

SELECT '3. how long a retired fact lived' AS measure;
SELECT CASE
           WHEN days < 1 THEN 'a. under 1 day'
           WHEN days < 7 THEN 'b. 1 to 7 days'
           WHEN days < 30 THEN 'c. 7 to 30 days'
           ELSE 'd. over 30 days'
       END AS lived,
       count(*) AS facts
FROM (SELECT julianday(retired_at) - julianday(created_at) AS days
      FROM facts WHERE retired_at IS NOT NULL)
GROUP BY lived ORDER BY lived;

SELECT '4. retired with a replacement, or with none' AS measure;
SELECT sum(replaced) AS replaced, sum(NOT replaced) AS not_replaced FROM (
    SELECT EXISTS (SELECT 1 FROM pair WHERE pair.old_id = facts.id) AS replaced
    FROM facts WHERE retired_at IS NOT NULL
);

SELECT '5. a replacement against what it replaced' AS measure;
SELECT count(*) AS pairs,
       round(avg(old_len)) AS avg_old_len,
       round(avg(new_len)) AS avg_new_len,
       sum(new_len > old_len) AS new_is_longer,
       sum(new_len < old_len) AS new_is_shorter
FROM pair;

SELECT '6. facts one replacement retired at once' AS measure;
SELECT retired_at_once, count(*) AS replacements FROM (
    SELECT count(*) AS retired_at_once FROM pair GROUP BY new_id
) GROUP BY retired_at_once ORDER BY retired_at_once;

SELECT '7. rewrites behind each active fact' AS measure;
WITH RECURSIVE line(root, id, depth) AS (
    SELECT id, id, 0 FROM facts WHERE is_active = 1
    UNION
    SELECT line.root, pair.old_id, line.depth + 1
    FROM line JOIN pair ON pair.new_id = line.id
    WHERE line.depth < 50
)
SELECT rewrites, count(*) AS active_facts FROM (
    SELECT root, max(depth) AS rewrites FROM line GROUP BY root
) GROUP BY rewrites ORDER BY rewrites;

SELECT '8. length of active and retired facts' AS measure;
SELECT is_active,
       count(*) AS facts,
       round(avg(length(content))) AS avg_len,
       max(length(content)) AS max_len
FROM facts GROUP BY is_active;

SELECT '9. stored conversation per user' AS measure;
SELECT user_id,
       count(*) AS messages,
       min(date(created_at)) AS oldest,
       max(date(created_at)) AS newest,
       count(DISTINCT date(created_at)) AS days_with_messages
FROM messages GROUP BY user_id;

SELECT '10. instructions per user' AS measure;
SELECT user_id, count(*) AS ever, sum(is_active) AS active FROM instructions GROUP BY user_id;
