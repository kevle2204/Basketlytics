-- Basketlytics workload, BEFORE tuning: runs against the tables src/seed.py builds.
-- Numbered to match Part C of the Phase 1 proposal. One statement per question.
-- "-- @Qn" starts a statement; "-- @reset" is run after a change statement so the next
-- measurement sees the same data (src/run_workload.py does this automatically).
-- Example inputs the dashboard would pass as parameters:
--   team    = Golden State Warriors, team_id 1610612744, NBA Stats abbreviation GSW
--   season  = 2015-16  (season_year 2015 in the NBA Database, season 2016 in NBA Stats)
--   player  = Stephen Curry, NBA Database id 201939, NBA Stats id curryst01
--   traded-in player for Q10 = LeBron James, NBA Stats id jamesle01

-- @Q1 Correlation between height (combine, without shoes) and scoring / rebounding.
-- Players are joined across the two sources through player_map; team-specific rows only,
-- weighted by games, so a traded player's combined total is not counted twice.
SELECT
  COUNT(*) AS players,
  ROUND(CORR(h.height_in, s.career_ppg), 3) AS corr_height_ppg,
  ROUND(CORR(h.height_in, s.career_orb), 3) AS corr_height_orb,
  ROUND(CORR(h.height_in, s.career_drb), 3) AS corr_height_drb
FROM (
  SELECT player_id, AVG(height_wo_shoes) AS height_in
  FROM cmpe138_project.draft_combine_stats
  WHERE height_wo_shoes IS NOT NULL
  GROUP BY player_id
) AS h
JOIN cmpe138_project.player_map AS m ON m.nba_player_id = h.player_id
JOIN (
  SELECT player_id,
         SUM(pts_per_game * g) / SUM(g) AS career_ppg,
         SUM(orb_per_game * g) / SUM(g) AS career_orb,
         SUM(drb_per_game * g) / SUM(g) AS career_drb
  FROM cmpe138_project.player_season_stats
  WHERE is_combined_total = FALSE AND g > 0
  GROUP BY player_id
) AS s ON s.player_id = m.stats_player_id;

-- @Q2 Average combine height per position (position as listed most often in NBA Stats).
SELECT
  p.position,
  COUNT(*) AS players,
  ROUND(AVG(h.height_in), 2) AS avg_height_in,
  ROUND(MIN(h.height_in), 2) AS min_height_in,
  ROUND(MAX(h.height_in), 2) AS max_height_in
FROM (
  SELECT player_id, AVG(height_wo_shoes) AS height_in
  FROM cmpe138_project.draft_combine_stats
  WHERE height_wo_shoes IS NOT NULL
  GROUP BY player_id
) AS h
JOIN cmpe138_project.player_map AS m ON m.nba_player_id = h.player_id
JOIN (
  SELECT player_id, APPROX_TOP_COUNT(pos, 1)[OFFSET(0)].value AS position
  FROM cmpe138_project.player_season_stats
  WHERE is_combined_total = FALSE
  GROUP BY player_id
) AS p ON p.player_id = m.stats_player_id
GROUP BY p.position
ORDER BY avg_height_in DESC;

-- @Q3 A team's average offensive stats per quarter (1st-4th) in a season, from play-by-play:
-- points, assists, offensive rebounds, field goal percentage, 3-pointers made.
-- Reviewed: the dry run estimates 1.25 GB, over our 1 GB default cap, because play_by_play
-- has no season column and the description strings must be read for every event. Cap raised
-- for this statement only.
-- @max_bytes 2e9
WITH team_games AS (
  SELECT game_id
  FROM cmpe138_project.game
  WHERE season_year = 2015 AND season_type = 'Regular Season'
    AND 1610612744 IN (team_id_home, team_id_away)
),
ev AS (
  SELECT
    p.game_id, p.period, p.eventmsgtype, p.player2_id,
    COALESCE(p.player1_team_id, IF(p.player1_id >= 1610610000, p.player1_id, NULL)) AS team_id,
    CONCAT(IFNULL(p.homedescription, ''), ' ', IFNULL(p.visitordescription, '')) AS descr,
    LAG(p.eventmsgtype) OVER w AS prev_type,
    LAG(COALESCE(p.player1_team_id, IF(p.player1_id >= 1610610000, p.player1_id, NULL))) OVER w AS prev_team
  FROM cmpe138_project.play_by_play AS p
  JOIN team_games AS g ON g.game_id = p.game_id
  WINDOW w AS (PARTITION BY p.game_id ORDER BY p.eventnum)
)
SELECT
  period,
  COUNT(DISTINCT game_id) AS games,
  ROUND(SUM(CASE WHEN eventmsgtype = 1 THEN IF(descr LIKE '%3PT%', 3, 2)
                 WHEN eventmsgtype = 3 AND descr NOT LIKE '%MISS%' THEN 1 ELSE 0 END)
        / COUNT(DISTINCT game_id), 2) AS avg_points,
  ROUND(COUNTIF(eventmsgtype = 1 AND player2_id > 0) / COUNT(DISTINCT game_id), 2) AS avg_assists,
  ROUND(COUNTIF(eventmsgtype = 4 AND prev_type IN (2, 3) AND prev_team = team_id)
        / COUNT(DISTINCT game_id), 2) AS avg_off_rebounds,
  ROUND(SAFE_DIVIDE(COUNTIF(eventmsgtype = 1), COUNTIF(eventmsgtype IN (1, 2))), 3) AS fg_pct,
  ROUND(COUNTIF(eventmsgtype = 1 AND descr LIKE '%3PT%') / COUNT(DISTINCT game_id), 2) AS avg_3pm
FROM ev
WHERE team_id = 1610612744 AND period BETWEEN 1 AND 4
GROUP BY period
ORDER BY period;

-- @Q4 A team's average defensive stats per quarter in a season: blocks, steals, defensive rebounds.
WITH team_games AS (
  SELECT game_id
  FROM cmpe138_project.game
  WHERE season_year = 2015 AND season_type = 'Regular Season'
    AND 1610612744 IN (team_id_home, team_id_away)
),
ev AS (
  SELECT
    p.game_id, p.period, p.eventmsgtype, p.player2_id, p.player2_team_id, p.player3_id, p.player3_team_id,
    COALESCE(p.player1_team_id, IF(p.player1_id >= 1610610000, p.player1_id, NULL)) AS team_id,
    LAG(p.eventmsgtype) OVER w AS prev_type,
    LAG(COALESCE(p.player1_team_id, IF(p.player1_id >= 1610610000, p.player1_id, NULL))) OVER w AS prev_team
  FROM cmpe138_project.play_by_play AS p
  JOIN team_games AS g ON g.game_id = p.game_id
  WINDOW w AS (PARTITION BY p.game_id ORDER BY p.eventnum)
)
SELECT
  period,
  COUNT(DISTINCT game_id) AS games,
  ROUND(COUNTIF(eventmsgtype = 2 AND player3_id > 0 AND player3_team_id = 1610612744)
        / COUNT(DISTINCT game_id), 2) AS avg_blocks,
  ROUND(COUNTIF(eventmsgtype = 5 AND player2_id > 0 AND player2_team_id = 1610612744)
        / COUNT(DISTINCT game_id), 2) AS avg_steals,
  ROUND(COUNTIF(eventmsgtype = 4 AND prev_type IN (2, 3) AND team_id = 1610612744
                AND prev_team != 1610612744) / COUNT(DISTINCT game_id), 2) AS avg_def_rebounds
FROM ev
WHERE period BETWEEN 1 AND 4
GROUP BY period
ORDER BY period;

-- @Q5 Offensive vs. defensive (non-offensive) fouls a team commits per quarter in a season.
-- eventmsgtype 6 = foul; action types 4 and 26 are offensive / offensive charge;
-- technical-type fouls are counted separately.
WITH team_games AS (
  SELECT game_id
  FROM cmpe138_project.game
  WHERE season_year = 2015 AND season_type = 'Regular Season'
    AND 1610612744 IN (team_id_home, team_id_away)
)
SELECT
  p.period,
  COUNT(DISTINCT p.game_id) AS games,
  COUNTIF(p.eventmsgactiontype IN (4, 26)) AS offensive_fouls,
  COUNTIF(p.eventmsgactiontype IN (11, 12, 13, 16, 18, 19, 25, 30)) AS technical_fouls,
  COUNTIF(p.eventmsgactiontype NOT IN (4, 26, 11, 12, 13, 16, 18, 19, 25, 30)) AS defensive_fouls,
  ROUND(COUNTIF(p.eventmsgactiontype IN (4, 26)) / COUNT(DISTINCT p.game_id), 2) AS avg_offensive_fouls,
  ROUND(COUNTIF(p.eventmsgactiontype NOT IN (4, 26, 11, 12, 13, 16, 18, 19, 25, 30))
        / COUNT(DISTINCT p.game_id), 2) AS avg_defensive_fouls
FROM cmpe138_project.play_by_play AS p
JOIN team_games AS g ON g.game_id = p.game_id
WHERE p.eventmsgtype = 6 AND p.player1_team_id = 1610612744 AND p.period BETWEEN 1 AND 4
GROUP BY p.period
ORDER BY p.period;

-- @Q6 CHANGED from the proposal ("salary vs. score"): neither dataset has salaries, so the
-- question is now the correlation between a player's age and scoring, per decade.
-- One row per player-season: the combined total when the player was traded, else the team row.
SELECT
  DIV(s.season_start_year, 10) * 10 AS decade,
  COUNT(*) AS player_seasons,
  ROUND(CORR(s.age, s.pts_per_game), 3) AS corr_age_ppg,
  ROUND(AVG(s.age), 1) AS avg_age
FROM (
  SELECT ps.season_start_year, ps.age, ps.pts_per_game
  FROM cmpe138_project.player_season_stats AS ps
  JOIN cmpe138_project.player_map AS m ON m.stats_player_id = ps.player_id
  WHERE ps.g >= 20
  QUALIFY ROW_NUMBER() OVER (PARTITION BY ps.player_id, ps.season ORDER BY ps.is_combined_total DESC) = 1
) AS s
GROUP BY decade
ORDER BY decade;

-- @Q7 How one player's stats changed over their career, with year-over-year change.
SELECT
  p.full_name, s.season_label, s.team, s.age, s.g, s.mp_per_game, s.pts_per_game, s.trb_per_game,
  s.ast_per_game, s.fg_percent,
  ROUND(s.pts_per_game - LAG(s.pts_per_game) OVER (ORDER BY s.season), 1) AS pts_change,
  ROUND(s.trb_per_game - LAG(s.trb_per_game) OVER (ORDER BY s.season), 1) AS trb_change,
  ROUND(s.ast_per_game - LAG(s.ast_per_game) OVER (ORDER BY s.season), 1) AS ast_change
FROM cmpe138_project.player AS p
JOIN cmpe138_project.player_map AS m ON m.nba_player_id = p.id
JOIN cmpe138_project.player_season_stats AS s ON s.player_id = m.stats_player_id
WHERE p.id = 201939
QUALIFY ROW_NUMBER() OVER (PARTITION BY s.season ORDER BY s.is_combined_total DESC) = 1
ORDER BY s.season;

-- @Q8 CHANGE STATEMENT (INSERT). Project a player's next-season stats from their last three
-- seasons (weights 3-2-1, most recent heaviest) and store the projection.
INSERT INTO cmpe138_project.player_projection
  (stats_player_id, projected_season, based_on_seasons, pts_per_game, trb_per_game, ast_per_game, created_at)
WITH one_row_per_season AS (
  SELECT s.player_id, s.season, s.pts_per_game, s.trb_per_game, s.ast_per_game
  FROM cmpe138_project.player_season_stats AS s
  JOIN cmpe138_project.player_map AS m ON m.stats_player_id = s.player_id
  WHERE m.nba_player_id = 201939
  QUALIFY ROW_NUMBER() OVER (PARTITION BY s.season ORDER BY s.is_combined_total DESC) = 1
),
seasons AS (
  SELECT *, ROW_NUMBER() OVER (ORDER BY season DESC) AS recency
  FROM one_row_per_season
)
SELECT
  player_id,
  MAX(season) + 1,
  COUNT(*),
  ROUND(SUM(pts_per_game * (4 - recency)) / SUM(4 - recency), 1),
  ROUND(SUM(trb_per_game * (4 - recency)) / SUM(4 - recency), 1),
  ROUND(SUM(ast_per_game * (4 - recency)) / SUM(4 - recency), 1),
  CURRENT_TIMESTAMP()
FROM seasons
WHERE recency <= 3
GROUP BY player_id;
-- @reset
DELETE FROM cmpe138_project.player_projection WHERE TRUE;

-- @Q9 A team's performance at home vs. away in a season.
SELECT
  t.full_name,
  x.venue,
  COUNT(*) AS games,
  ROUND(AVG(x.pts), 1) AS avg_pts,
  ROUND(AVG(x.opp_pts), 1) AS avg_opp_pts,
  ROUND(AVG(x.fg_pct), 3) AS avg_fg_pct,
  ROUND(AVG(x.reb), 1) AS avg_reb,
  ROUND(COUNTIF(x.wl = 'W') / COUNT(*), 3) AS win_pct
FROM (
  SELECT team_id_home AS team_id, 'home' AS venue, pts_home AS pts, pts_away AS opp_pts,
         fg_pct_home AS fg_pct, reb_home AS reb, wl_home AS wl, season_year, season_type
  FROM cmpe138_project.game
  UNION ALL
  SELECT team_id_away, 'away', pts_away, pts_home, fg_pct_away, reb_away, wl_away, season_year, season_type
  FROM cmpe138_project.game
) AS x
JOIN cmpe138_project.team AS t ON t.id = x.team_id
WHERE x.team_id = 1610612744 AND x.season_year = 2015 AND x.season_type = 'Regular Season'
GROUP BY t.full_name, x.venue;

-- @Q10 CHANGE STATEMENT (INSERT). Project a team's scoring if a player from another team joins
-- it: team's points per game, plus the incoming player's points per game, minus those of the
-- team's highest-minute player at the same position, who loses the spot. Stores the scenario.
INSERT INTO cmpe138_project.team_projection
  (team_id, season_year, added_player_id, replaced_player_id, current_pts, projected_pts, created_at)
WITH team_pts AS (
  SELECT AVG(IF(team_id_home = 1610612744, pts_home, pts_away)) AS ppg
  FROM cmpe138_project.game
  WHERE season_year = 2015 AND season_type = 'Regular Season'
    AND 1610612744 IN (team_id_home, team_id_away)
),
incoming AS (
  SELECT player_id, pos, pts_per_game
  FROM cmpe138_project.player_season_stats
  WHERE player_id = 'jamesle01' AND season = 2016
  QUALIFY ROW_NUMBER() OVER (ORDER BY is_combined_total DESC) = 1
),
replaced AS (
  SELECT s.player_id, s.pts_per_game
  FROM cmpe138_project.player_season_stats AS s
  JOIN cmpe138_project.team_season_map AS tsm
    ON tsm.abbreviation = s.team AND tsm.season = s.season
  JOIN incoming AS i ON i.pos = s.pos
  WHERE tsm.team_id = 1610612744 AND s.season = 2016
  QUALIFY ROW_NUMBER() OVER (ORDER BY s.mp_per_game * s.g DESC) = 1
)
SELECT 1610612744, 2015, i.player_id, r.player_id, ROUND(tp.ppg, 1),
       ROUND(tp.ppg + i.pts_per_game - IFNULL(r.pts_per_game, 0), 1), CURRENT_TIMESTAMP()
FROM team_pts AS tp
CROSS JOIN incoming AS i
LEFT JOIN replaced AS r ON TRUE;
-- @reset
DELETE FROM cmpe138_project.team_projection WHERE TRUE;

-- @Q11 Player efficiency (box-score EFF per game) leaderboard for a season:
-- (PTS + REB + AST + STL + BLK - missed FG - missed FT - TOV), players with 40+ games.
SELECT
  p.full_name, s.team, s.pos, s.g,
  ROUND(s.pts_per_game + s.trb_per_game + s.ast_per_game + s.stl_per_game + s.blk_per_game
        - (s.fga_per_game - s.fg_per_game) - (s.fta_per_game - s.ft_per_game) - s.tov_per_game, 1) AS eff
FROM cmpe138_project.player_season_stats AS s
JOIN cmpe138_project.player_map AS m ON m.stats_player_id = s.player_id
JOIN cmpe138_project.player AS p ON p.id = m.nba_player_id
WHERE s.season = 2016 AND s.g >= 40
QUALIFY ROW_NUMBER() OVER (PARTITION BY s.player_id ORDER BY s.is_combined_total DESC) = 1
ORDER BY eff DESC
LIMIT 25;
