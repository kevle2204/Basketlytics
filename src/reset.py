"""Put cmpe138_project back to the seeded state and print the row-count check.

    python src/reset.py            # empty the two tables the application writes, then check every table
    python src/reset.py --tuned    # also (re)build the tuned tables the application reads (tuning.sql)
    python src/reset.py --check    # only print the row-count check

The application only ever writes to player_projection (Q8) and team_projection (Q10); the seed
leaves both empty. Deleting their rows therefore restores the seeded state, and the check proves
it: every table's row count (from table metadata, no query bytes) must equal the seeded count.
To rebuild every table from the Kaggle sources instead, rerun python src/seed.py.
"""
import argparse
import sys
import time

import bq
from run_workload import parse, ROOT


def build_tuned(client):
    print('Rebuilding the tuned tables from tuning.sql (CREATE OR REPLACE, about 4.6 GB processed) ...')
    for s in parse(ROOT / 'tuning.sql'):
        r = bq.run(client, s['sql'], label=s['id'], cap=s.get('max_bytes', bq.CAP))
        print(f"  {s['id']:<4} {r['statement_type']:<22} billed {bq.mb(r['bytes_billed']):>10}  {r['elapsed_ms']:>6,} ms")


def print_check(client, project):
    print(f'Row-count check, {project}.{bq.DATASET} (table metadata, no query bytes):')
    ok = True
    for c in bq.row_counts(client, project):
        rows = 'missing' if c['rows'] is None else f"{c['rows']:,}"
        status = 'OK' if c['ok'] else f"MISMATCH (seeded: {c['expected']:,})"
        tag = '  [tuning.sql]' if c['tuned'] else ''
        print(f"  {c['table']:<22} {rows:>12} rows  {status}{tag}")
        ok &= c['ok']
    print('All tables match the seeded state.' if ok else 'NOT the seeded state (see MISMATCH above).')
    return ok


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--project', help='defaults to $GOOGLE_CLOUD_PROJECT')
    p.add_argument('--tuned', action='store_true', help='also rebuild play_by_play_tuned, team_quarter_stats, game_tuned')
    p.add_argument('--check', action='store_true', help='only print the row-count check')
    args = p.parse_args()
    project = bq.project_id(args.project)
    client = bq.make_client(project)
    t = time.time()
    if not args.check:
        print(f'Resetting {project}.{bq.DATASET} ...')
        for d in bq.reset(client):
            print(f"  DELETE FROM {d['table']} WHERE TRUE: {d['deleted']} rows deleted")
        if args.tuned:
            build_tuned(client)
    ok = print_check(client, project)
    print(f'({time.time() - t:.1f} s)')
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
