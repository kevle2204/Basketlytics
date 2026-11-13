-- Keys for cmpe138_project. BigQuery accepts these and does not check them (NOT ENFORCED);
-- sql/key_checks.sql compares each table's row count with the distinct count of its key.
-- Run by src/seed.py after loading. Drops come first so the file is safe to run twice.

-- 1. drop foreign keys
ALTER TABLE cmpe138_project.game DROP CONSTRAINT IF EXISTS fk_game_home_team;
ALTER TABLE cmpe138_project.game DROP CONSTRAINT IF EXISTS fk_game_away_team;
ALTER TABLE cmpe138_project.play_by_play DROP CONSTRAINT IF EXISTS fk_pbp_game;
ALTER TABLE cmpe138_project.play_by_play DROP CONSTRAINT IF EXISTS fk_pbp_player1;
ALTER TABLE cmpe138_project.play_by_play DROP CONSTRAINT IF EXISTS fk_pbp_player2;
ALTER TABLE cmpe138_project.play_by_play DROP CONSTRAINT IF EXISTS fk_pbp_player3;
ALTER TABLE cmpe138_project.draft_combine_stats DROP CONSTRAINT IF EXISTS fk_combine_player;
ALTER TABLE cmpe138_project.player_map DROP CONSTRAINT IF EXISTS fk_map_player;
ALTER TABLE cmpe138_project.team_season_map DROP CONSTRAINT IF EXISTS fk_tsm_team;
ALTER TABLE cmpe138_project.team_projection DROP CONSTRAINT IF EXISTS fk_tproj_team;

-- 2. drop primary keys
ALTER TABLE cmpe138_project.team DROP PRIMARY KEY IF EXISTS;
ALTER TABLE cmpe138_project.player DROP PRIMARY KEY IF EXISTS;
ALTER TABLE cmpe138_project.game DROP PRIMARY KEY IF EXISTS;
ALTER TABLE cmpe138_project.play_by_play DROP PRIMARY KEY IF EXISTS;
ALTER TABLE cmpe138_project.draft_combine_stats DROP PRIMARY KEY IF EXISTS;
ALTER TABLE cmpe138_project.player_season_stats DROP PRIMARY KEY IF EXISTS;
ALTER TABLE cmpe138_project.team_season_map DROP PRIMARY KEY IF EXISTS;
ALTER TABLE cmpe138_project.player_map DROP PRIMARY KEY IF EXISTS;
ALTER TABLE cmpe138_project.player_projection DROP PRIMARY KEY IF EXISTS;
ALTER TABLE cmpe138_project.team_projection DROP PRIMARY KEY IF EXISTS;

-- 3. primary keys
ALTER TABLE cmpe138_project.team ADD PRIMARY KEY (id) NOT ENFORCED;
ALTER TABLE cmpe138_project.player ADD PRIMARY KEY (id) NOT ENFORCED;
ALTER TABLE cmpe138_project.game ADD PRIMARY KEY (game_id) NOT ENFORCED;
ALTER TABLE cmpe138_project.play_by_play ADD PRIMARY KEY (game_id, eventnum) NOT ENFORCED;
ALTER TABLE cmpe138_project.draft_combine_stats ADD PRIMARY KEY (player_id, season) NOT ENFORCED;
ALTER TABLE cmpe138_project.player_season_stats ADD PRIMARY KEY (player_id, season, team) NOT ENFORCED;
ALTER TABLE cmpe138_project.team_season_map ADD PRIMARY KEY (season, abbreviation) NOT ENFORCED;
ALTER TABLE cmpe138_project.player_map ADD PRIMARY KEY (nba_player_id) NOT ENFORCED;
ALTER TABLE cmpe138_project.player_projection ADD PRIMARY KEY (stats_player_id, projected_season, created_at) NOT ENFORCED;
ALTER TABLE cmpe138_project.team_projection ADD PRIMARY KEY (team_id, season_year, added_player_id, created_at) NOT ENFORCED;

-- 4. foreign keys
ALTER TABLE cmpe138_project.game ADD CONSTRAINT fk_game_home_team FOREIGN KEY (team_id_home) REFERENCES cmpe138_project.team(id) NOT ENFORCED;
ALTER TABLE cmpe138_project.game ADD CONSTRAINT fk_game_away_team FOREIGN KEY (team_id_away) REFERENCES cmpe138_project.team(id) NOT ENFORCED;
ALTER TABLE cmpe138_project.play_by_play ADD CONSTRAINT fk_pbp_game FOREIGN KEY (game_id) REFERENCES cmpe138_project.game(game_id) NOT ENFORCED;
ALTER TABLE cmpe138_project.play_by_play ADD CONSTRAINT fk_pbp_player1 FOREIGN KEY (player1_id) REFERENCES cmpe138_project.player(id) NOT ENFORCED;
ALTER TABLE cmpe138_project.play_by_play ADD CONSTRAINT fk_pbp_player2 FOREIGN KEY (player2_id) REFERENCES cmpe138_project.player(id) NOT ENFORCED;
ALTER TABLE cmpe138_project.play_by_play ADD CONSTRAINT fk_pbp_player3 FOREIGN KEY (player3_id) REFERENCES cmpe138_project.player(id) NOT ENFORCED;
ALTER TABLE cmpe138_project.draft_combine_stats ADD CONSTRAINT fk_combine_player FOREIGN KEY (player_id) REFERENCES cmpe138_project.player(id) NOT ENFORCED;
ALTER TABLE cmpe138_project.player_map ADD CONSTRAINT fk_map_player FOREIGN KEY (nba_player_id) REFERENCES cmpe138_project.player(id) NOT ENFORCED;
ALTER TABLE cmpe138_project.team_season_map ADD CONSTRAINT fk_tsm_team FOREIGN KEY (team_id) REFERENCES cmpe138_project.team(id) NOT ENFORCED;
ALTER TABLE cmpe138_project.team_projection ADD CONSTRAINT fk_tproj_team FOREIGN KEY (team_id) REFERENCES cmpe138_project.team(id) NOT ENFORCED;
