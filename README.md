# Basketlytics

**Quick start** (after sections 3–5): `python src/seed.py`, then `python src/reset.py --tuned`, then **`python src/app.py`** and open http://127.0.0.1:5138.

## 1. What the application is

Basketlytics is an analytics dashboard for analysts and casual NBA fans. Users can explore and compare player and team statistics across games, quarters and seasons. It covers offensive and defensive performance by quarter, fouls, home vs. away results, career trends, player efficiency, combine-measurement correlations, and projections of a player's next season or of a team with a traded-in player.

The application is a small local web page (Flask), started with one command on a laptop; nothing is deployed. Each page answers one question from Part C of the proposal (Q1–Q11), shows BigQuery's dry-run **estimate before anything runs**, and after running shows the rows plus the bytes processed and billed. Two pages change data: **Q8** stores a projection of a player's next season and **Q10** stores a trade scenario. Each shows the table it writes to before and after the change. A **Reset** page (and `python src/reset.py`) puts the data back to the seeded state.

The data lives in BigQuery, dataset `cmpe138_project`. It comes from two Kaggle sources:

| Source | Version | License | Files used |
|---|---|---|---|
| [NBA Database](https://www.kaggle.com/datasets/wyattowalsh/basketball/versions/238) (Wyatt Walsh) | 238 | CC BY-SA 4.0 | `game`, `play_by_play`, `player`, `team`, `draft_combine_stats`, `common_player_info` (used only to build `player_map`) |
| [NBA Stats](https://www.kaggle.com/datasets/sumitrodatta/nba-aba-baa-stats/versions/57) (Sumitro Datta) | 57 | CC0 1.0 | `Player Per Game` (NBA and BAA rows only; ABA excluded), `Team Abbrev` |

## 2. System diagram

```mermaid
flowchart LR
  K[("Kaggle<br/>NBA Database v238<br/>NBA Stats v57")] -->|"src/seed.py<br/>clean + load jobs"| S
  subgraph BQ["BigQuery: cmpe138_project (US)"]
    S["Seeded tables<br/>team, player, game, play_by_play,<br/>draft_combine_stats, player_season_stats,<br/>team_season_map, player_map"]
    T["Tuned tables (tuning.sql)<br/>play_by_play_tuned, team_quarter_stats,<br/>game_tuned"]
    W["Written by the app<br/>player_projection (Q8)<br/>team_projection (Q10)"]
    S -->|"CREATE OR REPLACE<br/>(nightly refresh)"| T
  end
  B["Browser<br/>127.0.0.1:5138"] <-->|HTTP| A["src/app.py<br/>Flask on the laptop"]
  A -->|"dry run + SELECT<br/>(cache off, 1 GB cap)"| S
  A -->|"dry run + SELECT"| T
  A -->|"INSERT (Q8, Q10)"| W
  R["src/reset.py"] -->|"DELETE + row-count check"| W
  L["src/live_query.py<br/>src/run_workload.py"] -->|"workload.sql<br/>workload-after.sql"| BQ
```

Everything runs on the laptop except BigQuery: the app, the seed and the scripts talk to it with the Google Cloud client library, signed in with Application Default Credentials (section 4). The app reads the tuned design from Phase 2: Q3 and Q4 read `team_quarter_stats`, Q5 reads `play_by_play_tuned`, and Q9 and Q10 read `game_tuned`. The other questions read the seeded tables. The app writes only to `player_projection` and `team_projection`.

## 3. What to install

Install Python 3.10+ and the [Google Cloud CLI](https://cloud.google.com/sdk/docs/install). From the repository root:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

`requirements.txt` installs the BigQuery client, `kagglehub` (for the seed) and Flask (for the app).

Windows PowerShell activation: `.venv\Scripts\Activate.ps1`.

## 4. How to sign in

Use Application Default Credentials (ADC):

```bash
gcloud auth login
gcloud auth application-default login
```

The second command is required for Python; CLI login alone is not ADC. Credentials stay in your Cloud CLI configuration, outside the repository. Never commit keys, tokens, passwords or Kaggle credentials. Both Kaggle datasets download anonymously.

## 5. How to set the project ID

The team's project is `cmpe138-project-1`. Anyone can use their own project, with billing or credits and a budget alert configured:

```bash
export GOOGLE_CLOUD_PROJECT="YOUR_PROJECT_ID"
export BQ_LOCATION="US"
gcloud config set project "$GOOGLE_CLOUD_PROJECT"
gcloud auth application-default set-quota-project "$GOOGLE_CLOUD_PROJECT"
gcloud services enable bigquery.googleapis.com --project="$GOOGLE_CLOUD_PROJECT"
```

PowerShell: `$env:GOOGLE_CLOUD_PROJECT = "YOUR_PROJECT_ID"`. Every script reads `GOOGLE_CLOUD_PROJECT` (or `--project`), so no code changes are needed. The account needs permission to create BigQuery jobs, datasets and tables.

## 6. How to seed

```bash
python src/seed.py
```

The seed downloads the pinned Kaggle files (about 2.2 GB, almost all of it `play_by_play.csv`). It cleans and types them in Python and loads each table with a BigQuery **load job**. Load jobs are free: the seed runs no billed query scans. It creates the dataset if it is missing, then declares every key from [sql/keys.sql](sql/keys.sql) (`PRIMARY KEY ... NOT ENFORCED`, `FOREIGN KEY ... NOT ENFORCED`).

When it finishes it prints each table's row count from table metadata and checks it against the number of source rows it read.

**Safe to run twice.** Every table is loaded with `WRITE_TRUNCATE`, so it is replaced, not appended to. The key file drops each constraint before adding it. The two application tables (`player_projection` and `team_projection`) are created only if missing.

What the seed cleans:
- Seasons are standardized. Both sources get `season_label` (for example `2015-16`), and both get a start year: `game.season_year` and `player_season_stats.season_start_year`.
- `game_date` becomes a `DATE`.
- NBA Stats rows from the ABA are dropped.
- `is_combined_total` marks a traded player's combined `2TM`/`3TM` row, so it is not counted twice.
- `team_season_map` maps NBA Stats team abbreviations to `team.id` by season.
- `player_map` maps NBA Database player ids to NBA Stats ids. It matches on standardized names, uses career years to settle duplicate names, and leaves unresolved players unmatched.

Options:
- `--source-dir data/NBA1/csv` and `--stats-dir DIR`: use files you have already downloaded instead of downloading them.
- `--skip-play-by-play`: reload everything except the 2 GB table.

**Slow upload?** Loading `play_by_play` means uploading about 300 MB of gzip from your machine. If your connection is slow, run the same seed inside Google Cloud instead. Kaggle → Cloud Build → BigQuery stays on Google's network and takes about 10 minutes:

```bash
python src/cloud_seed.py      # submits src/seed.py to Cloud Build in $GOOGLE_CLOUD_PROJECT
```

### The seed's check

The row counts below are printed at the end of every seed run. To check the keys (row count vs. distinct key for every table, plus foreign-key orphans):

```bash
python src/run_workload.py sql/key_checks.sql --label key_checks --runs 1
python src/show_results.py key_checks
```

Expected row counts (from the team's two seed runs):

```text
BigQuery row counts (table metadata, no query bytes):
  cmpe138-project-1.cmpe138_project.draft_combine_stats: 1,202 rows  OK
  cmpe138-project-1.cmpe138_project.game: 65,698 rows  OK
  cmpe138-project-1.cmpe138_project.play_by_play: 13,592,899 rows  OK
  cmpe138-project-1.cmpe138_project.player: 4,831 rows  OK
  cmpe138-project-1.cmpe138_project.player_map: 4,831 rows  OK
  cmpe138-project-1.cmpe138_project.player_projection: 0 rows  OK
  cmpe138-project-1.cmpe138_project.player_season_stats: 32,142 rows  OK
  cmpe138-project-1.cmpe138_project.team: 30 rows  OK
  cmpe138-project-1.cmpe138_project.team_projection: 0 rows  OK
  cmpe138-project-1.cmpe138_project.team_season_map: 1,754 rows  OK
```

### Build the tuned tables (once, after the seed)

The application reads the Phase 2 "after" design, which `tuning.sql` builds from the seeded tables (about 4.6 GB processed, about 15 seconds):

```bash
python src/reset.py --tuned
```

It ends with the same row-count check as the reset (section 9), including the three tuned tables.


## 7. How to run the workload

Measurements run with the query cache off and `maximum_bytes_billed` set on every statement. The default cap is 1,000,000,000 bytes; the few statements that need more declare it with `-- @max_bytes`.

```bash
# before: the tables the seed builds
python src/run_workload.py workload.sql --label before --runs 3
# apply the tuning (builds play_by_play_tuned, team_quarter_stats, game_tuned next to the originals)
python src/run_workload.py tuning.sql --label tuning --runs 1
# after: the same numbering, reading the tuned tables
python src/run_workload.py workload-after.sql --label after --runs 3
# print what each run returned / measured
python src/show_results.py before
```

**One statement at a time, live.** `src/live_query.py` prints a statement's SQL and its dry-run estimate, waits for Enter, and only then runs it. The run uses the same settings as the measurements: cache off, same byte cap.

```bash
python src/live_query.py --list          # the statements in workload-after.sql
python src/live_query.py Q3              # Q3 as tuned (reads team_quarter_stats)
python src/live_query.py Q3 --before     # Q3 before tuning (reads play_by_play, ~1.25 GB, 2 GB cap)
python src/live_query.py --sql "SELECT COUNT(*) FROM cmpe138_project.player_projection"
```

For each statement, `run_workload.py` records:
- the dry-run estimate (what the console shows before you run);
- for each real run: bytes processed, bytes billed, elapsed time, slot time, the query plan, and the first result rows.

It writes them to `results/<label>.json`. Statements 8 and 10 change data (`INSERT`). The `-- @reset` statement after each one deletes what it inserted, so every measurement sees the same data. `--only Q3,Q5` runs a subset.

The statements are also plain SQL. You can paste any of them into the BigQuery console; turn off **Use cached results** in Query settings first.

## 8. How to start the application

With the venv active and `GOOGLE_CLOUD_PROJECT` set (sections 3–5), from the repository root:

```bash
python src/app.py
```

It checks that every table exists, loads the team and player pickers, opens a browser tab at **http://127.0.0.1:5138** and serves there until Ctrl-C. Options: `--project ID`, `--port N`, `--no-browser`. If it reports missing tuned tables, run `python src/reset.py --tuned` first.

Using it:
- **Team** pages (Q3 offense by quarter, Q4 defense by quarter, Q5 fouls by quarter, Q9 home vs. away): pick a team and season. Play-by-play covers 1996-97 to 2022-23, except 2012-13, which is missing from the source.
- **Player** pages: Q7 career and Q11 efficiency leaderboard. The player box suggests names as you type.
- **League** pages: Q1 height vs. scoring, Q2 height by position, Q6 age vs. scoring.
- Each page shows **Estimate before running (dry run)** as soon as it loads. **Run** executes the statement with the query cache off and `maximum_bytes_billed` = 1,000,000,000. The page then shows the rows, bytes processed, bytes billed, elapsed time and job id.
- **The two changes** (orange in the menu):
  - **Q8 Project a player's next season**: *Store projection* runs an `INSERT` into `player_projection`.
  - **Q10 Trade scenario**: *Store trade scenario* runs an `INSERT` into `team_projection`.

  Each page runs the same `SELECT` on that table before and after the `INSERT` and shows both results. The new row is highlighted. The `SELECT` is under "The query that shows the change".
- **Reset** empties both tables and shows the row-count check (section 9).

Every query the app runs is labelled `app=basketlytics` and `statement=<id>`, so its cost can be found in `INFORMATION_SCHEMA.JOBS_BY_PROJECT`.

## 9. How to reset

```bash
python src/reset.py
```

The application writes only to `player_projection` (Q8) and `team_projection` (Q10), and the seed leaves both empty. The reset therefore runs `DELETE FROM ... WHERE TRUE` on those two tables. It then prints the row-count check: every table's row count, read from table metadata (no query bytes), next to the count the seed produces. It ends with `All tables match the seeded state.` and exits 0, or names the mismatched table and exits 1. It takes a few seconds. The **Reset** page in the app does the same thing.

```text
Resetting cmpe138-project-1.cmpe138_project ...
  DELETE FROM player_projection WHERE TRUE: 1 rows deleted
  DELETE FROM team_projection WHERE TRUE: 1 rows deleted
Row-count check, cmpe138-project-1.cmpe138_project (table metadata, no query bytes):
  team                             30 rows  OK
  ...
  play_by_play             13,592,899 rows  OK
  ...
  game_tuned                   65,698 rows  OK  [tuning.sql]
All tables match the seeded state.
```

Other options:
- `python src/reset.py --check`: only the check.
- `python src/reset.py --tuned`: also rebuild the three tuned tables from `tuning.sql`.
- From scratch: `python src/seed.py` reloads every seeded table from Kaggle (`WRITE_TRUNCATE`). Follow it with `python src/reset.py --tuned`, because the seed does not build the tuned tables.
- Undo the tuning: `DROP TABLE cmpe138_project.play_by_play_tuned; DROP TABLE cmpe138_project.team_quarter_stats; DROP TABLE cmpe138_project.game_tuned;`.
- Start from scratch: rerun `python src/seed.py`. It replaces every seeded table.
- Remove everything: `bq rm -r -d "$GOOGLE_CLOUD_PROJECT:cmpe138_project"`.

## Repository layout

| Path | What it is |
|---|---|
| `src/seed.py` | the seed (whole slice into `cmpe138_project`) |
| `src/cloud_seed.py` | runs the seed in Cloud Build, for slow connections |
| `sql/keys.sql`, `sql/key_checks.sql` | key declarations and the key/orphan checks |
| `workload.sql` | the statements as they ran before tuning |
| `tuning.sql` | the statements that apply the changes |
| `workload-after.sql` | the same numbering, as they ran after tuning |
| `src/run_workload.py` | runs and measures any of the files above |
| `src/live_query.py` | one statement live: SQL, estimate, Enter, run |
| `src/app.py`, `src/queries.py`, `src/templates/`, `src/static/` | the application (Flask) and its parameterized statements |
| `src/bq.py` | BigQuery helpers shared by the app and the scripts (estimate, run, row counts, reset) |
| `src/reset.py` | reset to the seeded state + row-count check; `--tuned` builds the tuned tables |
| `results/*.json` | the measurements behind the Phase 2 report |
| `DEMO.md` | the Phase 3 demo runbook |
