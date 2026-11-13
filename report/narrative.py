"""Written parts of the Phase 2 report. Numbers quoted here were copied from results/*.json."""

MEMBERS = ['William Vu', 'Khanh Ngo', 'Ron Serrano', 'Kevin Le']
REPO_URL = 'https://github.com/kevle2204/Basketlytics'
TAG = 'phase-2'
SPEND_LINE = ('Total cost so far: <b>$0.00</b> (October 20 &ndash; November 12, 2026, Billing Account for '
              'Education), read on the Billing Reports page of cmpe138-project-1 on November 12, 2026. For scale: '
              'INFORMATION_SCHEMA.JOBS shows 229 queries billed 0.0275 TiB this month, inside the free 1 TiB.')
OWNERSHIP = [
    ('William Vu', 'Database management: the seed (src/seed.py, sql/keys.sql), loading into BigQuery, key checks. TODO: confirm'),
    ('Khanh Ngo', 'Programmer: Kaggle download code, environment / README setup, workload SQL. TODO: confirm'),
    ('Ron Serrano', 'Prompt engineer: TODO: name what Ron owns (e.g. Part D write-up, frequencies)'),
    ('Kevin Le', 'Project manager / basketball expert: application description, statement frequencies, checking results '
                 'against real NBA records. TODO: confirm'),
]
AI_DISCLOSURE = (
    'ChatGPT was used in Phase 1 to brainstorm project ideas. In Phase 2 the team used Claude Code '
    '(Anthropic, Claude Opus) to help write the seed script, the workload, tuning and after SQL, the '
    'measurement runner (src/run_workload.py) and the report generator, and to draft parts of this '
    'report&rsquo;s text. Every number in the report was produced by running the statements in BigQuery and '
    'is stored in results/*.json; the team reviewed the SQL results against known NBA records (for example, '
    'the 2015-16 Warriors&rsquo; 39-2 home and 34-7 away record in Q9).'
)

NARRATIVE = {
    'intro': (
        'Basketlytics is an NBA dashboard. This phase loads the real data into BigQuery, runs every '
        'question from Part C of our proposal as SQL, and measures which statements are expensive and what '
        'tuning did about it. Every measurement below was taken with the query cache off and '
        '<code>maximum_bytes_billed</code> set, by <code>src/run_workload.py</code>; the raw numbers, job ids and '
        'query plans are in <code>results/*.json</code> in the repository. Example inputs used throughout: Golden '
        'State Warriors (team_id 1610612744), season 2015-16, Stephen Curry (201939 / curryst01).'),
    'tables_moved': (
        '<b>What moved since the proposal.</b> (1) <code>play_by_play</code> has 13,592,899 rows, not 1,359,290: '
        'the proposal figure dropped a digit. (2) We added <code>player_map</code> and <code>team_season_map</code>, '
        'the cross-source mapping tables the proposal promised, plus <code>player_projection</code> and '
        '<code>team_projection</code>, which the two change statements write to. (3) <code>player_season_stats</code> '
        'is the NBA Stats <i>Player Per Game</i> file with ABA rows removed, at Kaggle version 57; versions are '
        'pinned because that dataset is updated during the season (v57 already holds part of 2026-27). '
        '(4) The last three tables were built by tuning.sql (Part C). The seeded tables total about 2.9 GB, the '
        'whole dataset about 6.3 GB, under the 10 GB ceiling.'),
    'keys_intro': (
        'Keys are declared in <code>sql/keys.sql</code> with <code>PRIMARY KEY (...) NOT ENFORCED</code> and '
        '<code>FOREIGN KEY ... REFERENCES ... NOT ENFORCED</code>; the seed runs it after every load. '
        'Because BigQuery does not check them, <code>sql/key_checks.sql</code> runs one query per table comparing '
        '<code>COUNT(*)</code> with <code>COUNT(DISTINCT key)</code>, and one orphan query per main foreign key.'),
    'keys_findings': (
        '<b>Findings.</b> <code>game</code> has 56 duplicate game_ids: every All-Star game from the source is stored '
        'twice, once labelled &ldquo;All-Star&rdquo; and once &ldquo;All Star&rdquo;. <code>play_by_play</code> has 7,360 '
        '(game_id, eventnum) pairs that appear twice; all 7,360 are exact copies, in 620 games, all from 2020-21. We '
        'kept the seeded tables as faithful copies of the source and handle the duplicates where they matter: '
        'tuning.sql collapses the All-Star duplicates before joining, because the first version of that join turned '
        '13,592,899 events into 13,607,358 (the orphan query shows the same inflated count). None of the duplicates '
        'touch our 2015-16 examples. Orphans: 1,285 home and 1,347 away team ids in <code>game</code> belong to '
        'defunct franchises that <code>team</code> (30 current teams) does not list; 903,450 of the 931,930 '
        'player1_id orphans in play-by-play are team ids (team rebounds, team fouls), not players; 388 of 1,202 '
        'combine records are prospects who never played and so are not in <code>player</code>. 4,556 of 4,831 '
        'players (94%) matched across the two sources; the 275 others stay unmatched rather than guessed.'),
    'seed': (
        '<code>src/seed.py</code> downloads the pinned Kaggle files (wyattowalsh/basketball v238, '
        'sumitrodatta/nba-aba-baa-stats v57), cleans and types them in Python, and loads each table with a load job '
        'and <code>WRITE_TRUNCATE</code>, so a second run replaces rather than appends; it then re-declares the keys '
        '(drops first) and prints every table&rsquo;s row count from table metadata next to the number of source rows '
        'it read. It reads the project from <code>GOOGLE_CLOUD_PROJECT</code> or <code>--project</code>, so it works in '
        'any member&rsquo;s project. We ran it twice in <code>cmpe138-project-1</code>; both runs printed the same counts '
        '(13,592,899 play-by-play rows) with every table OK. Uploading the 368 MB gzip of play-by-play is slow on home '
        'connections, so <code>src/cloud_seed.py</code> runs the same script inside Cloud Build (about 10 minutes, '
        'Kaggle download at ~49 MB/s); both paths are in the README.'),
    'workload_intro': (
        '<code>workload.sql</code> has one statement per proposal question, numbered to match. Q8 and Q10 change data '
        '(INSERT); each is followed in the file by a <code>-- @reset</code> DELETE that the runner executes after every '
        'run so the next measurement sees the same data. The reads join, filter and summarize, and every statement '
        'names its columns. The frequencies assume a modest launch: about 2,000 team-page views and 3,000 '
        'player-page views a day; each view runs the statements its page shows.'),
    'workload_changed': (
        '<b>Changed questions.</b> Q6 was &ldquo;salary vs. score&rdquo;; neither source has salaries, so Q6 keeps its '
        'number and now correlates age with scoring per decade. Q3 and Q4 compute per-quarter stats from play-by-play '
        '(the proposal listed whole-game <code>game</code> columns, which cannot be split by quarter). Offensive and '
        'defensive rebounds are inferred from the previous event: a rebound after a miss by the same team is offensive.'),
    'step2': (
        'The estimate is the dry run (what the console shows before running); processed, billed and elapsed are '
        'from the first real run with the cache off. On these unclustered tables every estimate equals the bytes '
        'processed exactly. Q3&rsquo;s estimate of 1.25 GB is over our Phase 1 cap of 1 GB, so, as the proposal '
        'said, we reviewed it before raising the cap to 2 GB for that one statement. Small statements are billed '
        'more than they process: BigQuery bills at least 10 MiB <i>per table referenced</i>, so Q7, which reads three '
        'tables, processes 3.1 MB and is billed 31.5 MB. Elapsed time is noisy: Q11&rsquo;s first run took 12 s because it overlapped our second seed run replacing the tables; its next two runs took 357 and 364 ms, which is why step 6 reports medians of three.'),
    'step3': (
        '<b>Q3 dominates</b> (52.4% of bytes processed per day), with Q4 second (39.8%) and Q5 third (7.4%): the three '
        'statements that read play_by_play account for 99.6% of the daily bytes. Q7 runs most often (3,000 a day) '
        'but reads a 3 MB slice, so it is under 0.2% of processed bytes. The slow statements are the INSERTs (Q8 and '
        'Q10, about 1 second each), and they are among the cheapest.'),
    'step4': (
        '<ol>'
        '<li><b>Summary table <code>team_quarter_stats</code> (aimed at Q3 and Q4, 92% of the daily bytes).</b> Both '
        'statements filter one team and one season, but play_by_play has no season or team-of-game column, so each '
        'call reads the game_id, event and player-team columns of all 13.6 million events, plus the two description '
        'strings in Q3, and keeps about 36,000. They then compute the same window (LAG over each game) and the same '
        'per-quarter counts every time. One row per team, period and game (244,461 rows, 32 MB) answers both. It is '
        'denormalized: it is refreshed nightly after the data load, so it can be up to a day stale, and any '
        'correction to play_by_play must be followed by a refresh.</li>'
        '<li><b>Partition and cluster play-by-play: <code>play_by_play_tuned</code> (aimed at Q5).</b> Q5 filters on '
        'one season, <code>eventmsgtype = 6</code> (fouls) and the fouling team (<code>player1_team_id</code>), and needs '
        'the foul action type, which the summary table does not keep. We copy season_year, season_type and game_date '
        'in from game (removing Q5&rsquo;s join), partition by <code>RANGE_BUCKET(season_year, 1946..2031)</code>, and '
        'cluster by <code>eventmsgtype, player1_team_id</code>, the order Q5 filters in. The summary table is also '
        'built from this copy.</li>'
        '<li><b>Partition and cluster game: <code>game_tuned</code> (aimed at Q9 and the game reads in Q10).</b> Q9 '
        'filters one team and one season. We also moved the filter inside each branch of its UNION ALL. game is '
        '28 MB, under Google&rsquo;s ~64 MB guideline, so we expected little from clustering, and we expected the '
        '10 MiB-per-table billing minimum to hide any gain in billed bytes. We measured it anyway.</li>'
        '</ol>'),
    'step5': (
        'The writes: the INSERTs are unchanged by the tuning (Q8 reads the same 1.5 MB; Q10 drops from 5.4 MB to '
        '1.8 MB because it now reads game_tuned) and their billed bytes do not move (31.5 and 41.9 MB, the per-table '
        'minimum). The reset DELETEs process under 100 bytes on the empty-again projection tables. The new recurring '
        'write is the nightly refresh of team_quarter_stats, 1.71 GB a day; it is now 1.5% of the after total. '
        'Refreshing only the current season&rsquo;s partition of play_by_play_tuned would cut it further, but we '
        'priced and measured the full rebuild.'),
    'step6_intro': (
        'Three runs of every statement on each design, cache off (every run reported <code>cache_hit = false</code>). '
        'Every tuned statement returned exactly the same rows as before; the result rows are stored in the results '
        'files.'),
    'tuned_ids': ['Q3', 'Q4', 'Q5', 'Q9', 'Q10'],
    'plan_stmt': 'Q3',
    'plan_words': (
        '<b>What changed in the plan.</b> Before, Q3 runs in ten stages. Stage S00 reads the 65,698 games and keeps '
        'the 82 Warriors games; S03 reads all 13,593,299 play-by-play records and joins them to those games with '
        '<code>INNER HASH JOIN EACH WITH ALL</code>, a broadcast join, since the 82-row side is tiny and is sent to '
        'each of the 50 parallel workers. The biggest drop in the whole plan is there: 13.6 million records in, '
        '36,248 out. The next stages shuffle those events by game for the LAG window and aggregate down to four '
        'rows: 8,462 slot-milliseconds in all. After, Q3 is a single stage that reads the 244,461 summary rows and '
        'writes four: 25 slot-milliseconds. Note the stage reads the whole summary table: at 32 MB it is below the '
        'size where clustering skips blocks, which is why the after estimate equals the bytes processed.'),
    'plan_screens': (
        '<p><b>Screenshots.</b> Console Execution graph for the two jobs above: TODO, paste screenshots here '
        '(BigQuery &rarr; Personal history &rarr; job id &rarr; Execution graph).</p>'),
    'd1': (
        'Before tuning, Q3 dominated with 2,508 GB of the 4,786 GB processed per day (52.4%), followed by Q4 (39.8%). '
        'We expected a play-by-play statement to win, since that is the only large table, but not that the '
        'frequency multiplication would leave every statement except three below 0.2%; Q7, the most frequent, '
        'contributes 9 GB. After tuning, Q3 still leads by bytes processed (48.7 of 113 GB a day, after it fell from '
        '1,254 MB to 24.3 MB per call), but by <i>billed</i> bytes Q7 now dominates: 94.4 GB billed a day against '
        'Q3&rsquo;s 50.3 GB. Q7 did not get more expensive. It moved to the top because Q3 got 50 times cheaper, '
        'and because Q7 reads three small tables at 3,000 calls a day, each billed at the 10 MiB minimum. We did not '
        'expect a 3 MB query to become our largest bill.'),
    'd2': (
        'For the before design the dry run was exact on every statement, because no table was clustered. The '
        'largest gap was Q5 after tuning: the console estimated 40.0 MB and the run processed 22.6 MB (56%). On a '
        'clustered table the estimate is an upper bound: BigQuery prices the matching partition (season 2015) up front '
        'but only discovers at run time which clustered blocks hold <code>eventmsgtype = 6</code> and the Warriors, '
        'and skips the rest. The gap between our step-4 prediction and the measurement was largest for change 3: '
        'partitioning game cut Q9 from 5.6 MB to 0.13 MB processed (98%), but billed bytes stayed at 20.97 MB '
        '(two tables at the 10 MiB minimum), and its median time got worse, 193 ms to 466 ms. That is noise at this size, '
        'not a speed-up. The change that helped processed bytes the most saved no money.'),
    'd3': (
        'Our arithmetic assumes every call is a fresh, uncached query. In real use BigQuery&rsquo;s result cache '
        '(on by default, kept 24 hours) answers a repeated identical query for 0 bytes. The team page for a popular '
        'team and season, or Curry&rsquo;s career page, would be cached after the first call, so the real daily bytes '
        'could be far below 113 GB. That would also shrink Q7&rsquo;s billed share, though the nightly refresh '
        'invalidates the cache for the summary table. The frequencies themselves are guesses, too. To check, we would '
        'log each Flask endpoint call with its parameters and compare it with '
        '<code>INFORMATION_SCHEMA.JOBS_BY_PROJECT</code> (<code>total_bytes_billed</code> and '
        '<code>cache_hit</code>, grouped by statement label and day) after the December 3 launch. Our size is also '
        'fixed: the play-by-play source ends in 2022-23, and adding seasons grows the refresh linearly but not the '
        'Q3/Q4/Q5 reads, which stay inside one season.'),
}
