"""BigQuery helpers shared by the application (app.py), the reset (reset.py) and live_query.py.

Every query runs with the query cache OFF and maximum_bytes_billed set, the same rules the
Phase 2 measurements used, and is labelled app=basketlytics, statement=<id> so it can be found
in INFORMATION_SCHEMA.JOBS_BY_PROJECT.
"""
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime

from google.api_core.exceptions import NotFound
from google.cloud import bigquery

DATASET = 'cmpe138_project'
CAP = 1_000_000_000  # Phase 1 cap: 1,000,000,000 bytes billed per query

# Row counts after a seed with the pinned sources (NBA Database v238, NBA Stats v57).
SEEDED_ROWS = {
    'team': 30,
    'player': 4_831,
    'game': 65_698,
    'play_by_play': 13_592_899,
    'draft_combine_stats': 1_202,
    'player_season_stats': 32_142,
    'team_season_map': 1_754,
    'player_map': 4_831,
    'player_projection': 0,
    'team_projection': 0,
}
# Built from the seeded tables by tuning.sql (the Phase 2 "after" design the application reads).
TUNED_ROWS = {
    'play_by_play_tuned': 13_592_899,
    'team_quarter_stats': 244_461,
    'game_tuned': 65_698,
}
# The only tables the application writes to (Q8 and Q10). Emptying them restores the seeded state.
WRITTEN_BY_APP = ('player_projection', 'team_projection')


def project_id(explicit=None):
    project = explicit or os.environ.get('GOOGLE_CLOUD_PROJECT')
    if not project:
        raise SystemExit('Set GOOGLE_CLOUD_PROJECT (export GOOGLE_CLOUD_PROJECT=your-project-id) or pass --project')
    return project


def make_client(project):
    return bigquery.Client(project=project, location=os.environ.get('BQ_LOCATION', 'US'))


def _param(name, value):
    if isinstance(value, bool):
        kind = 'BOOL'
    elif isinstance(value, int):
        kind = 'INT64'
    elif isinstance(value, float):
        kind = 'FLOAT64'
    else:
        kind = 'STRING'
    return bigquery.ScalarQueryParameter(name, kind, value)


def _config(params, **kw):
    return bigquery.QueryJobConfig(
        query_parameters=[_param(k, v) for k, v in (params or {}).items()],
        use_query_cache=False, **kw)


def estimate(client, sql, params=None):
    """Dry run: the bytes the console shows before running. Free; nothing is billed."""
    job = client.query(sql, job_config=_config(params, dry_run=True))
    return job.total_bytes_processed


def run(client, sql, params=None, label='adhoc', cap=CAP, max_rows=200):
    """Run one statement (cache off, capped) and return its rows and what it cost."""
    cfg = _config(params, maximum_bytes_billed=cap,
                  labels={'app': 'basketlytics', 'statement': label.lower()})
    job = client.query(sql, job_config=cfg)
    result = job.result()
    columns = [f.name for f in (result.schema or [])]
    rows = []
    if job.statement_type == 'SELECT':
        for i, r in enumerate(result):
            if i >= max_rows:
                break
            rows.append([fmt(v) for v in r.values()])
    return {
        'columns': columns,
        'rows': rows,
        'job_id': job.job_id,
        'statement_type': job.statement_type,
        'bytes_processed': job.total_bytes_processed or 0,
        'bytes_billed': job.total_bytes_billed or 0,
        'elapsed_ms': round((job.ended - job.started).total_seconds() * 1000),
        'cache_hit': bool(job.cache_hit),
        'dml_rows': job.num_dml_affected_rows,
        'cap': cap,
    }


def fmt(v):
    if v is None:
        return ''
    if isinstance(v, datetime):
        return v.strftime('%Y-%m-%d %H:%M:%S')
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, float):
        return f'{v:g}' if abs(v) < 1e6 else f'{v:,.0f}'
    return str(v)


def mb(n):
    """Bytes as the console shows them (decimal MB)."""
    if n is None:
        return '?'
    return f'{n / 1e6:,.1f} MB' if n < 1e9 else f'{n / 1e9:,.2f} GB'


def row_counts(client, project, include_tuned=True):
    """Row count of every table from table metadata (no query, no bytes) next to the seeded count."""
    expected = dict(SEEDED_ROWS, **(TUNED_ROWS if include_tuned else {}))

    def count(table):
        try:
            return client.get_table(f'{project}.{DATASET}.{table}').num_rows
        except NotFound:  # a missing table is reported, not raised
            return None

    with ThreadPoolExecutor(max_workers=8) as pool:
        counts = dict(zip(expected, pool.map(count, expected)))
    return [{'table': t, 'rows': counts[t], 'expected': want, 'ok': counts[t] == want,
             'tuned': t in TUNED_ROWS} for t, want in expected.items()]


def reset(client):
    """Put the data back to the seeded state: delete everything the application wrote."""
    out = []
    for table in WRITTEN_BY_APP:
        r = run(client, f'DELETE FROM {DATASET}.{table} WHERE TRUE', label=f'reset_{table}')
        out.append({'table': table, 'deleted': r['dml_rows'] or 0, 'bytes_billed': r['bytes_billed']})
    return out
