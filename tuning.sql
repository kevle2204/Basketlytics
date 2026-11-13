-- Basketlytics tuning: builds the "after" design next to the seeded tables (nothing is dropped).
-- Run after the seed:  python src/run_workload.py tuning.sql --label tuning --runs 1
-- Every statement is CREATE OR REPLACE, so this file is safe to run twice.

-- @T1 Change 1: play_by_play rebuilt partitioned by season and clustered by event type and team.
-- Aimed at Q5 (fouls), which filters on one season, eventmsgtype = 6, and the fouling team.
-- season_year / season_type / game_date are copied from game so the filter needs no join.
-- @max_bytes 5e9
CREATE OR REPLACE TABLE cmpe138_project.play_by_play_tuned
PARTITION BY RANGE_BUCKET(season_year, GENERATE_ARRAY(1946, 2031, 1))
CLUSTER BY eventmsgtype, player1_team_id
AS
SELECT p.*, g.season_year, g.season_type, g.game_date
FROM cmpe138_project.play_by_play AS p
JOIN (
  -- game has 56 game_ids stored twice (All-Star games labelled both 'All-Star' and 'All Star');
  -- collapse them so the join does not duplicate those games' events.
  SELECT game_id, ANY_VALUE(season_year) AS season_year,
         IF(LOGICAL_OR(season_type LIKE 'All%Star'), 'All-Star', ANY_VALUE(season_type)) AS season_type,
         ANY_VALUE(game_date) AS game_date
  FROM cmpe138_project.game
  GROUP BY game_id
) AS g ON g.game_id = p.game_id;

-- @T1k
ALTER TABLE cmpe138_project.play_by_play_tuned ADD PRIMARY KEY (game_id, eventnum) NOT ENFORCED;

-- @T2 Change 2: summary table of per-team, per-quarter box-score counts, built from play-by-play.
-- Aimed at Q3 and Q4 (team offense / defense by quarter), the two most frequent play-by-play reads.
-- One row = one team in one period of one game. Refreshed nightly (this statement), so it can be
-- up to one day stale: denormalized, and it must be rebuilt whenever play_by_play changes.
-- @max_bytes 5e9
CREATE OR REPLACE TABLE cmpe138_project.team_quarter_stats
CLUSTER BY team_id, season_year
AS
WITH ev AS (
  SELECT
    p.season_year, p.season_type, p.game_id, p.period, p.eventmsgtype,
    p.player2_id, p.player2_team_id, p.player3_id, p.player3_team_id,
    COALESCE(p.player1_team_id, IF(p.player1_id >= 1610610000, p.player1_id, NULL)) AS team_id,
    CONCAT(IFNULL(p.homedescription, ''), ' ', IFNULL(p.visitordescription, '')) AS descr,
    LAG(p.eventmsgtype) OVER w AS prev_type,
    LAG(COALESCE(p.player1_team_id, IF(p.player1_id >= 1610610000, p.player1_id, NULL))) OVER w AS prev_team
  FROM cmpe138_project.play_by_play_tuned AS p
  WINDOW w AS (PARTITION BY p.game_id ORDER BY p.eventnum)
),
credits AS (
  SELECT season_year, season_type, game_id, period, team_id,
    CASE WHEN eventmsgtype = 1 THEN IF(descr LIKE '%3PT%', 3, 2)
         WHEN eventmsgtype = 3 AND descr NOT LIKE '%MISS%' THEN 1 ELSE 0 END AS pts,
    IF(eventmsgtype = 1, 1, 0) AS fgm,
    IF(eventmsgtype IN (1, 2), 1, 0) AS fga,
    IF(eventmsgtype = 1 AND descr LIKE '%3PT%', 1, 0) AS fg3m,
    IF(eventmsgtype = 3 AND descr NOT LIKE '%MISS%', 1, 0) AS ftm,
    IF(eventmsgtype = 1 AND player2_id > 0, 1, 0) AS ast,
    IF(eventmsgtype = 4 AND prev_type IN (2, 3) AND prev_team = team_id, 1, 0) AS oreb,
    IF(eventmsgtype = 4 AND prev_type IN (2, 3) AND prev_team != team_id, 1, 0) AS dreb,
    0 AS blk, 0 AS stl
  FROM ev WHERE team_id IS NOT NULL
  UNION ALL
  SELECT season_year, season_type, game_id, period, player3_team_id, 0, 0, 0, 0, 0, 0, 0, 0, 1, 0
  FROM ev WHERE eventmsgtype = 2 AND player3_id > 0
  UNION ALL
  SELECT season_year, season_type, game_id, period, player2_team_id, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1
  FROM ev WHERE eventmsgtype = 5 AND player2_id > 0
)
SELECT season_year, season_type, game_id, team_id, period,
       SUM(pts) AS pts, SUM(fgm) AS fgm, SUM(fga) AS fga, SUM(fg3m) AS fg3m, SUM(ftm) AS ftm,
       SUM(ast) AS ast, SUM(oreb) AS oreb, SUM(dreb) AS dreb, SUM(blk) AS blk, SUM(stl) AS stl
FROM credits
GROUP BY season_year, season_type, game_id, team_id, period;

-- @T2k
ALTER TABLE cmpe138_project.team_quarter_stats ADD PRIMARY KEY (game_id, team_id, period) NOT ENFORCED;

-- @T3 Change 3: game rebuilt partitioned by season and clustered by the two team columns.
-- Aimed at Q9 (home vs. away), which filters one team and one season, and at the game reads in
-- Q5 and Q10. game is only ~25 MB, under Google's ~64 MB guidance, so we expect clustering alone
-- to do little; partition pruning on season_year should still cut bytes processed.
-- @max_bytes 1e9
CREATE OR REPLACE TABLE cmpe138_project.game_tuned
PARTITION BY RANGE_BUCKET(season_year, GENERATE_ARRAY(1946, 2031, 1))
CLUSTER BY team_id_home, team_id_away
AS
SELECT * FROM cmpe138_project.game;

-- @T3k
ALTER TABLE cmpe138_project.game_tuned ADD PRIMARY KEY (game_id) NOT ENFORCED;
