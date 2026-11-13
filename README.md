# Basketlytics

## 1. What the application is

Basketlytics is an analytics dashboard for analysts and casual NBA fans. Users can explore and compare player and team statistics across games, quarters and seasons. It covers offensive and defensive performance by quarter, fouls, home vs. away results, career trends, player efficiency, combine-measurement correlations, and projections of a player's next season or of a team with a traded-in player.

The data lives in BigQuery, dataset `cmpe138_project`. It comes from two Kaggle sources:

| Source | Version | License | Files used |
|---|---|---|---|
| [NBA Database](https://www.kaggle.com/datasets/wyattowalsh/basketball/versions/238) (Wyatt Walsh) | 238 | CC BY-SA 4.0 | `game`, `play_by_play`, `player`, `team`, `draft_combine_stats`, `common_player_info` (used only to build `player_map`) |
| [NBA Stats](https://www.kaggle.com/datasets/sumitrodatta/nba-aba-baa-stats/versions/57) (Sumitro Datta) | 57 | CC0 1.0 | `Player Per Game` (NBA and BAA rows only; ABA excluded), `Team Abbrev` |

## 2. System diagram

To come. For now the pipeline is: Kaggle CSV → `src/seed.py` (clean, load) → BigQuery `cmpe138_project` → `workload.sql` / `tuning.sql` / `workload-after.sql` (measured by `src/run_workload.py`). The Flask app comes later.

## 3. What to install

Install Python 3.10+ and the [Google Cloud CLI](https://cloud.google.com/sdk/docs/install). From the repository root:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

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
# rebuild the report (report/phase2-report.html and .pdf)
python src/make_report.py
```

For each statement, `run_workload.py` records:
- the dry-run estimate (what the console shows before you run);
- for each real run: bytes processed, bytes billed, elapsed time, slot time, the query plan, and the first result rows.

It writes them to `results/<label>.json`. Statements 8 and 10 change data (`INSERT`). The `-- @reset` statement after each one deletes what it inserted, so every measurement sees the same data. `--only Q3,Q5` runs a subset.

The statements are also plain SQL. You can paste any of them into the BigQuery console; turn off **Use cached results** in Query settings first.

## 8. How to start the application

To come (due at the December 3 demo).

## 9. How to reset

- Projections written by the workload: `DELETE FROM cmpe138_project.player_projection WHERE TRUE;` and `DELETE FROM cmpe138_project.team_projection WHERE TRUE;` (the workload runner does this after each change statement).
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
| `results/*.json` | the measurements behind the Phase 2 report |
| `src/make_report.py`, `report/` | builds `phase2-report.pdf` from `results/` |
