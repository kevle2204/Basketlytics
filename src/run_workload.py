"""Run and measure a workload file (workload.sql, workload-after.sql, tuning.sql, sql/key_checks.sql).

For every statement: a dry run (the estimate the console shows before running), then --runs real
runs with the query cache OFF and maximum_bytes_billed set, recording bytes processed, bytes
billed, elapsed time, slot time and the query plan. A "-- @reset" block that follows a change
statement runs after each run, so the next measurement sees the same data.

Statement markers in the .sql file:
  -- @Q3 description     starts statement Q3 (any id works: @T1, @K_game ...)
  -- @reset              starts the reset for the statement above it
  -- @max_bytes 3e9      per-statement maximum_bytes_billed (default --max-bytes)
"""
import argparse
import json
import os
import re
import statistics
import time
from datetime import datetime, timezone
from pathlib import Path

from google.cloud import bigquery

ROOT = Path(__file__).resolve().parent.parent


def parse(path):
    stmts, cur, target = [], None, None
    for line in Path(path).read_text().splitlines():
        m = re.match(r'\s*--\s*@(\w+)\s*(.*)$', line)
        if m and m.group(1) == 'reset':
            target = 'reset'
            cur['reset'] = ''
            continue
        if m and m.group(1) == 'max_bytes':
            cur['max_bytes'] = int(float(m.group(2)))
            continue
        if m:
            cur = {'id': m.group(1), 'title': m.group(2).strip(), 'sql': '', 'reset': None}
            stmts.append(cur)
            target = 'sql'
            continue
        if cur is not None:
            cur[target] += line + '\n'
    for s in stmts:
        s['sql'] = s['sql'].strip().rstrip(';').strip()
        if s['reset']:
            s['reset'] = s['reset'].strip().rstrip(';').strip()
    return stmts


def plan(job):
    out = []
    for st in job.query_plan or []:
        out.append({
            'name': st.name,
            'records_read': st.records_read,
            'records_written': st.records_written,
            'shuffle_output_bytes': st.shuffle_output_bytes,
            'parallel_inputs': st.parallel_inputs,
            'slot_ms': st.slot_ms,
            'wait_ms_avg': st.wait_ms_avg, 'compute_ms_avg': st.compute_ms_avg,
            'read_ms_avg': st.read_ms_avg, 'write_ms_avg': st.write_ms_avg,
            'steps': [{'kind': s.kind, 'substeps': list(s.substeps)} for s in st.steps],
        })
    return out


def run_once(client, sql, cap, location):
    cfg = bigquery.QueryJobConfig(use_query_cache=False, maximum_bytes_billed=cap)
    job = client.query(sql, job_config=cfg, location=location)
    res = job.result(max_results=60)
    rows = [dict(r.items()) for r in res] if job.statement_type == 'SELECT' else []
    job.reload()
    elapsed = (job.ended - job.started).total_seconds() * 1000
    return {
        'job_id': job.job_id,
        'bytes_processed': job.total_bytes_processed,
        'bytes_billed': job.total_bytes_billed,
        'elapsed_ms': round(elapsed),
        'slot_ms': job.slot_millis,
        'cache_hit': job.cache_hit,
        'dml_rows': job.num_dml_affected_rows,
        'statement_type': job.statement_type,
        'plan': plan(job),
        'rows': rows,
    }


def dry_run(client, sql, location):
    cfg = bigquery.QueryJobConfig(dry_run=True, use_query_cache=False)
    try:
        return client.query(sql, job_config=cfg, location=location).total_bytes_processed
    except Exception as e:  # DDL that depends on an earlier statement cannot always be dry-run
        return f'dry run failed: {e}'.splitlines()[0][:200]


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('file')
    p.add_argument('--label', required=True, help='results/<label>.json')
    p.add_argument('--runs', type=int, default=3)
    p.add_argument('--only', help='comma-separated statement ids, e.g. Q3,Q4')
    p.add_argument('--max-bytes', type=float, default=1e9)
    p.add_argument('--project', default=os.environ.get('GOOGLE_CLOUD_PROJECT'))
    p.add_argument('--location', default=os.environ.get('BQ_LOCATION', 'US'))
    args = p.parse_args()
    if not args.project:
        p.error('Set GOOGLE_CLOUD_PROJECT or pass --project')
    client = bigquery.Client(project=args.project)
    client.default_query_job_config = bigquery.QueryJobConfig(default_dataset=f'{args.project}.cmpe138_project')
    only = set(args.only.split(',')) if args.only else None

    out_path = ROOT / 'results' / f'{args.label}.json'
    out_path.parent.mkdir(exist_ok=True)
    results = json.loads(out_path.read_text()) if out_path.exists() else {}
    for s in parse(args.file):
        if only and s['id'] not in only:
            continue
        cap = s.get('max_bytes', int(args.max_bytes))
        est = dry_run(client, s['sql'], args.location)
        runs, reset = [], None
        for i in range(args.runs):
            r = run_once(client, s['sql'], cap, args.location)
            if i < args.runs - 1:
                r.pop('plan')  # keep the plan and rows of the last run only
                r.pop('rows')
            runs.append(r)
            if s['reset']:
                reset = run_once(client, s['reset'], cap, args.location)
                reset.pop('plan')
                reset.pop('rows')
        times = [r['elapsed_ms'] for r in runs]
        results[s['id']] = {
            'title': s['title'], 'sql': s['sql'], 'max_bytes_billed': cap,
            'estimate_bytes': est, 'runs': runs,
            'median_elapsed_ms': statistics.median(times),
            'bytes_processed': runs[-1]['bytes_processed'], 'bytes_billed': runs[-1]['bytes_billed'],
            'reset': reset, 'measured_at': datetime.now(timezone.utc).isoformat(),
        }
        est_txt = f'{est:,}' if isinstance(est, int) else est
        print(f"{s['id']:>8}  est {est_txt:>16}  processed {runs[-1]['bytes_processed']:>15,}  "
              f"billed {runs[-1]['bytes_billed']:>15,}  elapsed {times} ms", flush=True)
        out_path.write_text(json.dumps(results, indent=1, default=str))
        time.sleep(0.5)


if __name__ == '__main__':
    # NOTE(Khanh): Very nice
    main()
