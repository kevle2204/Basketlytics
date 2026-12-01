# Phase 3 demo runbook (Tuesday, December 1, ENG 337)

Eight minutes of demo, then two minutes of questions. The clock starts when the team is called, so do everything in **Before the slot** first.

## Before the slot (laptop, hotspot ready)

```bash
cd Basketlytics
source .venv/bin/activate
gcloud auth application-default login        # only if the token has expired
export GOOGLE_CLOUD_PROJECT=cmpe138-project-1
python src/reset.py --check                  # must end "All tables match the seeded state."
```

Open three terminal tabs in the repository folder, each with the venv active and `GOOGLE_CLOUD_PROJECT` set. Make the font large enough for the projector. Keep the browser closed: the app opens its own tab.

## The eight minutes

| Time | Part | Presenter | What to type / click | What to point at |
|---|---|---|---|---|
| 0:00–0:45 | What Basketlytics is, system diagram | ___ | README section 2 (diagram) | Kaggle → seed → BigQuery; laptop app; the two tables it writes |
| 0:45–2:00 | **Reset from scratch + row-count check** | ___ | Tab 1: `python src/reset.py` | The two `DELETE`s, then every table `OK` against the seeded count, ending in `All tables match the seeded state.` The full seed takes about 10 minutes, so we show the reset. |
| 2:00–4:30 | **Workload queries, estimate first** | ___ | Tab 2: `python src/live_query.py Q3 --before`, read the estimate, press Enter. Then `python src/live_query.py Q3`. Then `python src/live_query.py Q5` | The estimate is printed before Enter. Q3 before: 1.25 GB (reads all of `play_by_play`). Q3 after: 24.3 MB (reads `team_quarter_stats`). Q5: estimate 40.0 MB, processed about 22.6 MB (clustered table) |
| 4:30–7:15 | **The application: a question, then a change** | ___ | Tab 3: `python src/app.py`. Q3 or Q9 page: estimate on screen, then **Run**. Then the **Q8** page: pick a player and press **Store projection**. | Q8 shows `player_projection` *Before* (0 rows), the INSERT (1 row affected, bytes) and *After* (1 row, highlighted): the query showing the change |
| 7:15–8:00 | Put the data back | ___ | App **Reset** page → **Reset**, or Tab 1 `python src/reset.py` | 1 row deleted; the check is `all OK` again |

If BigQuery is slow, skip `Q3 --before` (the slowest step) and quote its estimate from the table below.

## Numbers to have ready (measured; cache off)

| Statement | Reads | Estimate before tuning | Estimate after tuning | Billed after | Phase 2 change |
|---|---|---|---|---|---|
| Q3 offense by quarter | `team_quarter_stats` | 1,253.9 MB | 24.3 MB | 25.2 MB | summary table (change 2) |
| Q4 defense by quarter | `team_quarter_stats` | 952.2 MB | 18.5 MB | 18.9 MB | summary table (change 2) |
| Q5 fouls by quarter | `play_by_play_tuned` | 591.7 MB | 40.0 MB (processed 22.6 MB) | about 23 MB | partitioned + clustered (change 1) |
| Q9 home vs. away | `game_tuned` | 5.6 MB | 0.1 MB | 21.0 MB (10 MiB minimum × 2 tables) | partitioned + clustered (change 3) |
| Q7 career | three small tables | 3.1 MB | 3.1 MB | 31.5 MB (10 MiB minimum × 3 tables) | none |
| Q8 INSERT (change) | `player_season_stats`, `player_map` | 1.5 MB | 1.5 MB | 31.5 MB | none |
| Q10 INSERT (change) | `game_tuned` + stats tables | 5.4 MB | 1.8 MB | 41.9 MB | reads `game_tuned` |

In the app, the Q5 dry run for Warriors 2015-16 shows 22.6 MB rather than the 40.0 MB that `workload-after.sql` shows. Use `live_query.py Q5` if you want to talk about the gap between the estimate and the bytes processed.

## If something breaks

- `Reauthentication is needed` / `invalid_grant`: run `gcloud auth application-default login`.
- `Set GOOGLE_CLOUD_PROJECT`: run `export GOOGLE_CLOUD_PROJECT=cmpe138-project-1`.
- Port in use: run `python src/app.py --port 5139`.
- App says tuned tables are missing: run `python src/reset.py --tuned` (about 30 s).
- Reset check shows `MISMATCH` on a projection table: someone else ran the app. Run `python src/reset.py` again.
