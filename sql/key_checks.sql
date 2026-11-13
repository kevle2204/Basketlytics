-- One query per table: row count vs. distinct count of its declared PRIMARY KEY.
-- BigQuery does not enforce keys, so this is how we check them. Duplicates are a finding.
-- Run with:  python src/run_workload.py sql/key_checks.sql --label key_checks --runs 1
-- Then:      python src/show_results.py key_checks   (prints the result rows)

-- @K_team
SELECT 'team' AS tbl, COUNT(*) AS row_count, COUNT(DISTINCT id) AS distinct_keys
FROM cmpe138_project.team;

-- @K_player
SELECT 'player' AS tbl, COUNT(*) AS row_count, COUNT(DISTINCT id) AS distinct_keys
FROM cmpe138_project.player;

-- @K_game
SELECT 'game' AS tbl, COUNT(*) AS row_count, COUNT(DISTINCT game_id) AS distinct_keys
FROM cmpe138_project.game;

-- @K_play_by_play
-- @max_bytes 2e9
SELECT 'play_by_play' AS tbl, COUNT(*) AS row_count,
       COUNT(DISTINCT CONCAT(game_id, '-', CAST(eventnum AS STRING))) AS distinct_keys
FROM cmpe138_project.play_by_play;

-- @K_draft_combine_stats
SELECT 'draft_combine_stats' AS tbl, COUNT(*) AS row_count,
       COUNT(DISTINCT CONCAT(CAST(player_id AS STRING), '-', CAST(season AS STRING))) AS distinct_keys
FROM cmpe138_project.draft_combine_stats;

-- @K_player_season_stats
SELECT 'player_season_stats' AS tbl, COUNT(*) AS row_count,
       COUNT(DISTINCT CONCAT(player_id, '-', CAST(season AS STRING), '-', team)) AS distinct_keys
FROM cmpe138_project.player_season_stats;

-- @K_team_season_map
SELECT 'team_season_map' AS tbl, COUNT(*) AS row_count,
       COUNT(DISTINCT CONCAT(CAST(season AS STRING), '-', abbreviation)) AS distinct_keys
FROM cmpe138_project.team_season_map;

-- @K_player_map
SELECT 'player_map' AS tbl, COUNT(*) AS row_count, COUNT(DISTINCT nba_player_id) AS distinct_keys,
       COUNT(stats_player_id) AS matched, COUNT(DISTINCT stats_player_id) AS distinct_matched
FROM cmpe138_project.player_map;

-- @K_player_projection
SELECT 'player_projection' AS tbl, COUNT(*) AS row_count,
       COUNT(DISTINCT CONCAT(stats_player_id, '-', CAST(projected_season AS STRING), '-', CAST(created_at AS STRING))) AS distinct_keys
FROM cmpe138_project.player_projection;

-- @K_team_projection
SELECT 'team_projection' AS tbl, COUNT(*) AS row_count,
       COUNT(DISTINCT CONCAT(CAST(team_id AS STRING), '-', CAST(season_year AS STRING), '-', added_player_id, '-', CAST(created_at AS STRING))) AS distinct_keys
FROM cmpe138_project.team_projection;

-- Foreign-key orphans (also not enforced): rows whose reference has no match.
-- @F_game_team
SELECT 'game.team_id_home/away -> team.id' AS fk, COUNT(*) AS rows_checked,
       COUNTIF(th.id IS NULL) AS home_orphans, COUNTIF(ta.id IS NULL) AS away_orphans
FROM cmpe138_project.game AS g
LEFT JOIN cmpe138_project.team AS th ON th.id = g.team_id_home
LEFT JOIN cmpe138_project.team AS ta ON ta.id = g.team_id_away;

-- @F_pbp_game
-- @max_bytes 2e9
SELECT 'play_by_play.game_id -> game.game_id' AS fk, COUNT(*) AS rows_checked,
       COUNTIF(g.game_id IS NULL) AS orphans, COUNT(DISTINCT IF(g.game_id IS NULL, p.game_id, NULL)) AS orphan_games
FROM cmpe138_project.play_by_play AS p
LEFT JOIN cmpe138_project.game AS g ON g.game_id = p.game_id;

-- @F_pbp_player1
-- @max_bytes 2e9
SELECT 'play_by_play.player1_id -> player.id' AS fk, COUNTIF(p.player1_id > 0) AS rows_checked,
       COUNTIF(p.player1_id > 0 AND pl.id IS NULL) AS orphans,
       COUNTIF(p.player1_id >= 1610610000 AND pl.id IS NULL) AS orphans_that_are_team_ids
FROM cmpe138_project.play_by_play AS p
LEFT JOIN cmpe138_project.player AS pl ON pl.id = p.player1_id;

-- @F_combine_player
SELECT 'draft_combine_stats.player_id -> player.id' AS fk, COUNT(*) AS rows_checked,
       COUNTIF(pl.id IS NULL) AS orphans
FROM cmpe138_project.draft_combine_stats AS c
LEFT JOIN cmpe138_project.player AS pl ON pl.id = c.player_id;

-- @F_team_season_map_team
SELECT 'team_season_map.team_id -> team.id' AS fk, COUNT(*) AS rows_checked,
       COUNTIF(team_id IS NULL) AS unresolved_team_id,
       COUNTIF(team_id IS NOT NULL AND t.id IS NULL) AS orphans
FROM cmpe138_project.team_season_map AS m
LEFT JOIN cmpe138_project.team AS t ON t.id = m.team_id;
