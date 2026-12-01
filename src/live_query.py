"""Run one workload statement live: show its SQL and dry-run estimate, wait for Enter, then run it.

    python src/live_query.py Q3              # Q3 from workload-after.sql (the tuned design)
    python src/live_query.py Q3 --before     # Q3 from workload.sql (before tuning)
    python src/live_query.py --sql "SELECT COUNT(*) FROM cmpe138_project.player_projection"
    python src/live_query.py --list          # list the statements

The run uses the query cache OFF and the statement's maximum_bytes_billed (1 GB unless the
file sets -- @max_bytes), exactly like src/run_workload.py, so the numbers match Phase 2.
"""
import argparse

import bq
from run_workload import parse, ROOT


def show_table(res, limit=25):
    cols, rows = res['columns'], res['rows'][:limit]
    if not cols:
        return
    widths = [max(len(c), *(len(r[i]) for r in rows)) if rows else len(c) for i, c in enumerate(cols)]
    widths = [min(w, 28) for w in widths]
    line = lambda vals: '  '.join(str(v)[:w].ljust(w) for v, w in zip(vals, widths))  # noqa: E731
    print(line(cols))
    print('  '.join('-' * w for w in widths))
    for r in rows:
        print(line(r))
    if len(res['rows']) > limit:
        print(f'... {len(res["rows"]) - limit} more rows')


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('id', nargs='?', help='statement id, e.g. Q3')
    p.add_argument('--before', action='store_true', help='take the statement from workload.sql')
    p.add_argument('--file', help='any workload file (default workload-after.sql)')
    p.add_argument('--sql', help='run this SQL instead of a statement from a file')
    p.add_argument('--list', action='store_true')
    p.add_argument('--yes', action='store_true', help='do not wait for Enter')
    p.add_argument('--project', help='defaults to $GOOGLE_CLOUD_PROJECT')
    args = p.parse_args()

    path = ROOT / (args.file or ('workload.sql' if args.before else 'workload-after.sql'))
    stmts = {s['id'].upper(): s for s in parse(path)}
    if args.list:
        for s in stmts.values():
            print(f"{s['id']:>4}  {s['title'][:100]}")
        return
    if args.sql:
        stmt = {'id': 'adhoc', 'title': 'ad hoc', 'sql': args.sql.strip().rstrip(';'), 'reset': None}
    elif args.id and args.id.upper() in stmts:
        stmt = stmts[args.id.upper()]
    else:
        p.error(f'give a statement id from {path.name} ({", ".join(stmts)}) or --sql')

    client = bq.make_client(bq.project_id(args.project))
    cap = stmt.get('max_bytes', bq.CAP)
    print(f"== {stmt['id']} ({path.name if not args.sql else 'ad hoc'}): {stmt['title']}\n")
    print(stmt['sql'], '\n')
    est = bq.estimate(client, stmt['sql'])
    print(f'ESTIMATE (dry run, before running): {bq.mb(est)}  ({est:,} bytes)')
    print(f'maximum_bytes_billed: {cap:,}   query cache: off')
    if not args.yes:
        input('\nPress Enter to run it (Ctrl-C to stop) ... ')
    r = bq.run(client, stmt['sql'], label=stmt['id'], cap=cap)
    print()
    show_table(r)
    dml = f"   rows affected: {r['dml_rows']}" if r['dml_rows'] is not None else ''
    print(f"\nprocessed {bq.mb(r['bytes_processed'])} ({r['bytes_processed']:,} bytes)   "
          f"billed {bq.mb(r['bytes_billed'])}   elapsed {r['elapsed_ms']:,} ms   "
          f"cache_hit={r['cache_hit']}{dml}\njob {r['job_id']}")
    if stmt.get('reset'):
        print('\nThis statement changed data. Undo it with:  python src/reset.py')


if __name__ == '__main__':
    main()
