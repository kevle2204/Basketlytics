"""The application's statements: workload-after.sql (the tuned Phase 2 design) with the example
inputs (Warriors, 2015-16, Curry) replaced by query parameters the user picks in the interface.

Parameters, as the interface passes them:
  @team_id       team.id                               e.g. 1610612744 (Golden State Warriors)
  @season        season start year, as in game         e.g. 2015 (= 2015-16)
  @stats_season  the same season as NBA Stats labels it (end year) = @season + 1
  @player_id     player.id in the NBA Database          e.g. 201939 (Stephen Curry)
  @incoming_id   NBA Stats player id of a traded-in player, e.g. 'jamesle01'
"""

GROUPS = [
    ('Team', ['Q3', 'Q4', 'Q5', 'Q9', 'Q10']),
    ('Player', ['Q7', 'Q8', 'Q11']),
    ('League', ['Q1', 'Q2', 'Q6']),
]

# Seasons that each kind of season picker offers (start years).
PBP_SEASONS = [y for y in range(1996, 2023) if y != 2012]  # play-by-play has no 2012-13
GAME_SEASONS = list(range(1946, 2023))
STATS_SEASONS = list(range(1946, 2026))

QUESTIONS = {}


def q(qid, title, proposal, sql, params=(), kind='select', seasons=None, note='', view=None, view_title=''):
    QUESTIONS[qid] = dict(id=qid, title=title, proposal=proposal, sql=sql.strip(), params=list(params),
                          kind=kind, seasons=seasons, note=note, view=view.strip() if view else None,
                          view_title=view_title)


q('Q1', 'Height vs. scoring and rebounding',
  'Analyzes the correlation between height and scores',
  """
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
) AS s ON s.player_id = m.stats_player_id
""",
  note='Combine height without shoes (inches) against career per-game averages, weighted by games. '
       'Players are matched across the two sources through player_map.')

q('Q2', 'Average height per position',
  'Analyzes the average height per position',
  """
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
ORDER BY avg_height_in DESC
""",
  note='A player\'s position is the one NBA Stats lists most often for them.')

q('Q3', 'Team offense by quarter',
  "Calculate the team's average offensive stats (points, assists, offensive rebounds, field goal "
  'percentage, 3-pointers made) in each quarter (1st-4th)',
  """
SELECT
  period,
  COUNT(DISTINCT game_id) AS games,
  ROUND(SUM(pts) / COUNT(DISTINCT game_id), 2) AS avg_points,
  ROUND(SUM(ast) / COUNT(DISTINCT game_id), 2) AS avg_assists,
  ROUND(SUM(oreb) / COUNT(DISTINCT game_id), 2) AS avg_off_rebounds,
  ROUND(SAFE_DIVIDE(SUM(fgm), SUM(fga)), 3) AS fg_pct,
  ROUND(SUM(fg3m) / COUNT(DISTINCT game_id), 2) AS avg_3pm
FROM cmpe138_project.team_quarter_stats
WHERE team_id = @team_id AND season_year = @season AND season_type = 'Regular Season'
  AND period BETWEEN 1 AND 4
GROUP BY period
ORDER BY period
""",
  params=['team', 'season'], seasons=PBP_SEASONS,
  note='Reads the team_quarter_stats summary table (Phase 2 change 2) instead of 13.6 million '
       'play-by-play events. Regular season only.')

q('Q4', 'Team defense by quarter',
  "Calculates the team's average for defensive stats (blocks, steals, defensive rebounds)",
  """
SELECT
  period,
  COUNT(DISTINCT game_id) AS games,
  ROUND(SUM(blk) / COUNT(DISTINCT game_id), 2) AS avg_blocks,
  ROUND(SUM(stl) / COUNT(DISTINCT game_id), 2) AS avg_steals,
  ROUND(SUM(dreb) / COUNT(DISTINCT game_id), 2) AS avg_def_rebounds
FROM cmpe138_project.team_quarter_stats
WHERE team_id = @team_id AND season_year = @season AND season_type = 'Regular Season'
  AND period BETWEEN 1 AND 4
GROUP BY period
ORDER BY period
""",
  params=['team', 'season'], seasons=PBP_SEASONS,
  note='Reads the team_quarter_stats summary table (Phase 2 change 2). Regular season only.')

q('Q5', 'Fouls by quarter',
  'Analyze the amount of offensive and/or defensive fouls committed in each quarter (1st-4th)',
  """
SELECT
  p.period,
  COUNT(DISTINCT p.game_id) AS games,
  COUNTIF(p.eventmsgactiontype IN (4, 26)) AS offensive_fouls,
  COUNTIF(p.eventmsgactiontype IN (11, 12, 13, 16, 18, 19, 25, 30)) AS technical_fouls,
  COUNTIF(p.eventmsgactiontype NOT IN (4, 26, 11, 12, 13, 16, 18, 19, 25, 30)) AS defensive_fouls,
  ROUND(COUNTIF(p.eventmsgactiontype IN (4, 26)) / COUNT(DISTINCT p.game_id), 2) AS avg_offensive_fouls,
  ROUND(COUNTIF(p.eventmsgactiontype NOT IN (4, 26, 11, 12, 13, 16, 18, 19, 25, 30))
        / COUNT(DISTINCT p.game_id), 2) AS avg_defensive_fouls
FROM cmpe138_project.play_by_play_tuned AS p
WHERE p.season_year = @season AND p.season_type = 'Regular Season'
  AND p.eventmsgtype = 6 AND p.player1_team_id = @team_id AND p.period BETWEEN 1 AND 4
GROUP BY p.period
ORDER BY p.period
""",
  params=['team', 'season'], seasons=PBP_SEASONS,
  note='Reads play_by_play_tuned, partitioned by season_year and clustered by (eventmsgtype, '
       'player1_team_id) (Phase 2 change 1). On a clustered table the estimate is an upper bound: '
       'the run usually processes less.')

q('Q6', 'Age vs. scoring, by decade',
  'Analyzes the correlation between salary and score (changed: neither source has salaries, so '
  'this correlates age with scoring)',
  """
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
ORDER BY decade
""",
  note='One row per player-season (20+ games): the combined total when the player was traded, '
       'otherwise the team row, so no season is counted twice.')

q('Q7', "A player's career",
  "Analyze how a player's stats have changed over their career",
  """
SELECT
  p.full_name, s.season_label, s.team, s.age, s.g, s.mp_per_game, s.pts_per_game, s.trb_per_game,
  s.ast_per_game, s.fg_percent,
  ROUND(s.pts_per_game - LAG(s.pts_per_game) OVER (ORDER BY s.season), 1) AS pts_change,
  ROUND(s.trb_per_game - LAG(s.trb_per_game) OVER (ORDER BY s.season), 1) AS trb_change,
  ROUND(s.ast_per_game - LAG(s.ast_per_game) OVER (ORDER BY s.season), 1) AS ast_change
FROM cmpe138_project.player AS p
JOIN cmpe138_project.player_map AS m ON m.nba_player_id = p.id
JOIN cmpe138_project.player_season_stats AS s ON s.player_id = m.stats_player_id
WHERE p.id = @player_id
QUALIFY ROW_NUMBER() OVER (PARTITION BY s.season ORDER BY s.is_combined_total DESC) = 1
ORDER BY s.season
""",
  params=['player'],
  note='One row per season; a traded player\'s season is their combined total (2TM / 3TM). '
       'The *_change columns are the year-over-year change.')

q('Q8', "Project a player's next season",
  "Projects a player's future stats based on past stats (modifying data)",
  """
INSERT INTO cmpe138_project.player_projection
  (stats_player_id, projected_season, based_on_seasons, pts_per_game, trb_per_game, ast_per_game, created_at)
WITH one_row_per_season AS (
  SELECT s.player_id, s.season, s.pts_per_game, s.trb_per_game, s.ast_per_game
  FROM cmpe138_project.player_season_stats AS s
  JOIN cmpe138_project.player_map AS m ON m.stats_player_id = s.player_id
  WHERE m.nba_player_id = @player_id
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
GROUP BY player_id
""",
  params=['player'], kind='change',
  note='CHANGE: INSERTs one row into player_projection. The projection weights the player\'s last '
       'three seasons 3-2-1 (most recent heaviest).',
  view_title='player_projection (what the change wrote)',
  view="""
SELECT
  COALESCE(m.full_name, pp.stats_player_id) AS player,
  pp.stats_player_id,
  FORMAT('%d-%02d', pp.projected_season - 1, MOD(pp.projected_season, 100)) AS projected_season,
  pp.based_on_seasons, pp.pts_per_game, pp.trb_per_game, pp.ast_per_game, pp.created_at
FROM cmpe138_project.player_projection AS pp
LEFT JOIN cmpe138_project.player_map AS m ON m.stats_player_id = pp.stats_player_id
ORDER BY pp.created_at DESC
""")

q('Q9', 'Home vs. away',
  "A team's performance when playing an away game vs a home game",
  """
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
         fg_pct_home AS fg_pct, reb_home AS reb, wl_home AS wl
  FROM cmpe138_project.game_tuned
  WHERE season_year = @season AND season_type = 'Regular Season' AND team_id_home = @team_id
  UNION ALL
  SELECT team_id_away, 'away', pts_away, pts_home, fg_pct_away, reb_away, wl_away
  FROM cmpe138_project.game_tuned
  WHERE season_year = @season AND season_type = 'Regular Season' AND team_id_away = @team_id
) AS x
JOIN cmpe138_project.team AS t ON t.id = x.team_id
GROUP BY t.full_name, x.venue
""",
  params=['team', 'season'], seasons=GAME_SEASONS,
  note='Reads game_tuned, partitioned by season and clustered by the two team columns (Phase 2 change 3).')

q('Q10', 'Trade scenario: add a player to a team',
  'Projects team performance with a player not from the team picked by the user',
  """
INSERT INTO cmpe138_project.team_projection
  (team_id, season_year, added_player_id, replaced_player_id, current_pts, projected_pts, created_at)
WITH team_pts AS (
  SELECT AVG(IF(team_id_home = @team_id, pts_home, pts_away)) AS ppg
  FROM cmpe138_project.game_tuned
  WHERE season_year = @season AND season_type = 'Regular Season'
    AND @team_id IN (team_id_home, team_id_away)
),
incoming AS (
  SELECT player_id, pos, pts_per_game
  FROM cmpe138_project.player_season_stats
  WHERE player_id = @incoming_id AND season = @stats_season
  QUALIFY ROW_NUMBER() OVER (ORDER BY is_combined_total DESC) = 1
),
replaced AS (
  SELECT s.player_id, s.pts_per_game
  FROM cmpe138_project.player_season_stats AS s
  JOIN cmpe138_project.team_season_map AS tsm
    ON tsm.abbreviation = s.team AND tsm.season = s.season
  JOIN incoming AS i ON i.pos = s.pos
  WHERE tsm.team_id = @team_id AND s.season = @stats_season
  QUALIFY ROW_NUMBER() OVER (ORDER BY s.mp_per_game * s.g DESC) = 1
)
SELECT @team_id, @season, i.player_id, r.player_id, ROUND(tp.ppg, 1),
       ROUND(tp.ppg + i.pts_per_game - IFNULL(r.pts_per_game, 0), 1), CURRENT_TIMESTAMP()
FROM team_pts AS tp
CROSS JOIN incoming AS i
LEFT JOIN replaced AS r ON TRUE
""",
  params=['team', 'season', 'incoming'], kind='change', seasons=GAME_SEASONS,
  note='CHANGE: INSERTs one row into team_projection: the team\'s points per game, plus the incoming '
       'player\'s, minus those of the team\'s highest-minute player at the same position, who loses the spot.',
  view_title='team_projection (what the change wrote)',
  view="""
SELECT
  t.full_name AS team,
  FORMAT('%d-%02d', tp.season_year, MOD(tp.season_year + 1, 100)) AS season,
  COALESCE(ma.full_name, tp.added_player_id) AS added_player,
  COALESCE(mr.full_name, tp.replaced_player_id) AS replaced_player,
  tp.current_pts, tp.projected_pts,
  ROUND(tp.projected_pts - tp.current_pts, 1) AS pts_change,
  tp.created_at
FROM cmpe138_project.team_projection AS tp
JOIN cmpe138_project.team AS t ON t.id = tp.team_id
LEFT JOIN cmpe138_project.player_map AS ma ON ma.stats_player_id = tp.added_player_id
LEFT JOIN cmpe138_project.player_map AS mr ON mr.stats_player_id = tp.replaced_player_id
ORDER BY tp.created_at DESC
""")

q('Q11', 'Efficiency leaderboard',
  "Calculates player's efficiency using box score stats",
  """
SELECT
  p.full_name, s.team, s.pos, s.g,
  ROUND(s.pts_per_game + s.trb_per_game + s.ast_per_game + s.stl_per_game + s.blk_per_game
        - (s.fga_per_game - s.fg_per_game) - (s.fta_per_game - s.ft_per_game) - s.tov_per_game, 1) AS eff
FROM cmpe138_project.player_season_stats AS s
JOIN cmpe138_project.player_map AS m ON m.stats_player_id = s.player_id
JOIN cmpe138_project.player AS p ON p.id = m.nba_player_id
WHERE s.season = @stats_season AND s.g >= 40
QUALIFY ROW_NUMBER() OVER (PARTITION BY s.player_id ORDER BY s.is_combined_total DESC) = 1
ORDER BY eff DESC
LIMIT 25
""",
  params=['season'], seasons=STATS_SEASONS,
  note='EFF per game = PTS + REB + AST + STL + BLK - missed FG - missed FT - TOV; players with 40+ games.')

# Lookups for the pickers (tiny tables; the query cache is fine here).
TEAMS_SQL = 'SELECT id, full_name, abbreviation FROM cmpe138_project.team ORDER BY full_name'
PLAYERS_SQL = """
SELECT p.id, p.full_name, m.stats_player_id
FROM cmpe138_project.player AS p
JOIN cmpe138_project.player_map AS m ON m.nba_player_id = p.id
WHERE m.stats_player_id IS NOT NULL
ORDER BY p.full_name
"""
