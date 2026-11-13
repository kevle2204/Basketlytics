"""Seed cmpe138_project with the whole Basketlytics slice, using Application Default Credentials.

Every table is loaded with a BigQuery load job and WRITE_TRUNCATE, so running the seed twice
replaces the tables instead of doubling them. Load jobs and DDL are not billed as query bytes.
Keys are then (re)declared with PRIMARY KEY / FOREIGN KEY ... NOT ENFORCED from sql/keys.sql.

Sources (pinned versions so every member gets the same rows):
  * wyattowalsh/basketball, version 238 (NBA Database, CC BY-SA 4.0)
  * sumitrodatta/nba-aba-baa-stats, version 57 (NBA Stats, CC0 1.0)
"""
import argparse
import csv
import gzip
import os
import re
import sys
import tempfile
import unicodedata
from collections import defaultdict
from pathlib import Path

import kagglehub
from google.cloud import bigquery

csv.field_size_limit(sys.maxsize)

NBA_DB = 'wyattowalsh/basketball/versions/238'
NBA_STATS = 'sumitrodatta/nba-aba-baa-stats/versions/57'
DATASET = 'cmpe138_project'
ROOT = Path(__file__).resolve().parent.parent
LEAGUES = {'NBA', 'BAA'}  # ABA excluded, as the proposal says


# ---------------------------------------------------------------- source files
def source_file(args, handle, name, local_dir):
    """Use a pre-downloaded copy when --source-dir/--stats-dir has it, else download from Kaggle."""
    if local_dir:
        local = Path(local_dir) / Path(name).name
        if local.exists():
            return local
    return Path(kagglehub.dataset_download(handle, path=name))


def read_rows(path):
    with open(path, newline='', encoding='utf-8-sig') as f:
        yield from csv.DictReader(f)


# ---------------------------------------------------------------- value cleaning
def to_int(v):
    v = (v or '').strip()
    if v in ('', 'NA', 'nan', 'None'):
        return ''
    return str(int(float(v)))


def to_float(v):
    v = (v or '').strip()
    if v in ('', 'NA', 'nan', 'None'):
        return ''
    float(v)  # validate
    return v


def to_str(v):
    return (v or '').strip()


def to_date(v):
    v = to_str(v)
    return v[:10] if v else ''


def to_bool(v):
    v = to_str(v).upper()
    return {'1': 'true', '1.0': 'true', 'TRUE': 'true', 'Y': 'true',
            '0': 'false', '0.0': 'false', 'FALSE': 'false', 'N': 'false'}.get(v, '')


BQ_TYPE = {to_int: 'INT64', to_float: 'FLOAT64', to_str: 'STRING', to_date: 'DATE', to_bool: 'BOOL'}


def season_label(start_year):
    return f'{start_year}-{str(start_year + 1)[-2:]}'


# ---------------------------------------------------------------- loading
class Loader:
    def __init__(self, client, project, location, tmp):
        self.client, self.project, self.location, self.tmp = client, project, location, tmp
        self.counts = {}

    def load(self, table, schema, rows):
        """schema: list of (column, converter). rows: iterable of dicts already keyed by column."""
        path = Path(self.tmp) / f'{table}.csv.gz'
        n = 0
        cols = [c for c, _ in schema]
        with gzip.open(path, 'wt', newline='', encoding='utf-8', compresslevel=1) as out:
            w = csv.writer(out)
            for row in rows:
                w.writerow([conv(row.get(c)) for c, conv in schema])
                n += 1
        config = bigquery.LoadJobConfig(
            schema=[bigquery.SchemaField(c, BQ_TYPE[conv]) for c, conv in schema],
            source_format=bigquery.SourceFormat.CSV,
            allow_quoted_newlines=True,
            write_disposition=bigquery.WriteDisposition.WRITE_TRUNCATE,
        )
        table_id = f'{self.project}.{DATASET}.{table}'
        print(f'Loading {table_id} ({n:,} rows, {path.stat().st_size / 1e6:,.1f} MB gzip) ...', flush=True)
        with open(path, 'rb') as f:
            self.client.load_table_from_file(f, table_id, job_config=config,
                                              location=self.location).result()
        path.unlink()
        self.counts[table] = n
        return cols

    def create_empty(self, table, ddl_columns):
        self.client.query(
            f'CREATE TABLE IF NOT EXISTS `{self.project}.{DATASET}.{table}` ({ddl_columns})',
            location=self.location).result()
        self.counts[table] = 0


# ---------------------------------------------------------------- tables
def load_team(L, path):
    schema = [('id', to_int), ('full_name', to_str), ('abbreviation', to_str), ('nickname', to_str),
              ('city', to_str), ('state', to_str), ('year_founded', to_int)]
    L.load('team', schema, read_rows(path))


def load_player(L, path):
    schema = [('id', to_int), ('full_name', to_str), ('first_name', to_str), ('last_name', to_str),
              ('is_active', to_bool)]
    rows = list(read_rows(path))
    L.load('player', schema, rows)
    return rows


GAME_STATS = ['fgm', 'fga', 'fg_pct', 'fg3m', 'fg3a', 'fg3_pct', 'ftm', 'fta', 'ft_pct', 'oreb', 'dreb',
              'reb', 'ast', 'stl', 'blk', 'tov', 'pf', 'pts', 'plus_minus']
GAME_FLOATS = {'fg_pct', 'fg3_pct', 'ft_pct'}


def load_game(L, path):
    schema = [('game_id', to_str), ('season_id', to_str), ('season_year', to_int), ('season_label', to_str),
              ('season_type', to_str), ('game_date', to_date), ('min', to_int)]
    for side in ('home', 'away'):
        schema += [(f'team_id_{side}', to_int), (f'team_abbreviation_{side}', to_str),
                   (f'team_name_{side}', to_str), (f'matchup_{side}', to_str), (f'wl_{side}', to_str)]
        schema += [(f'{s}_{side}', to_float if s in GAME_FLOATS else to_int) for s in GAME_STATS]
        schema += [(f'video_available_{side}', to_int)]
    names = {}  # (season_start_year, team name) -> team_id, for the team/season map

    def rows():
        for r in read_rows(path):
            y = int(r['season_id'][1:])
            r['season_year'], r['season_label'] = str(y), season_label(y)
            for side in ('home', 'away'):
                names[(y, r[f'team_name_{side}'])] = r[f'team_id_{side}']
            yield r
    L.load('game', schema, rows())
    return names


PBP_SCHEMA = [
    ('game_id', to_str), ('eventnum', to_int), ('eventmsgtype', to_int), ('eventmsgactiontype', to_int),
    ('period', to_int), ('wctimestring', to_str), ('pctimestring', to_str), ('homedescription', to_str),
    ('neutraldescription', to_str), ('visitordescription', to_str), ('score', to_str), ('scoremargin', to_str)]
for _i in (1, 2, 3):
    PBP_SCHEMA += [(f'person{_i}type', to_int), (f'player{_i}_id', to_int), (f'player{_i}_name', to_str),
                   (f'player{_i}_team_id', to_int), (f'player{_i}_team_city', to_str),
                   (f'player{_i}_team_nickname', to_str), (f'player{_i}_team_abbreviation', to_str)]
PBP_SCHEMA += [('video_available_flag', to_int)]


def load_play_by_play(L, path):
    L.load('play_by_play', PBP_SCHEMA, read_rows(path))


COMBINE_STR = re.compile(r'(_ft_in$|^spot_|^off_drib_|^on_move_|^first_name$|^last_name$|^player_name$|^position$)')


def load_combine(L, path):
    header = next(csv.reader(open(path, newline='', encoding='utf-8-sig')))
    schema = []
    for c in header:
        if c in ('season', 'player_id'):
            schema.append((c, to_int))
        elif COMBINE_STR.search(c):
            schema.append((c, to_str))
        else:
            schema.append((c, to_float))
    L.load('draft_combine_stats', schema, read_rows(path))


PPG_INTS = {'season', 'age', 'g', 'gs'}
PPG_STRS = {'lg', 'player', 'player_id', 'team', 'pos'}


def load_player_season_stats(L, path):
    header = next(csv.reader(open(path, newline='', encoding='utf-8-sig')))
    schema = [(c, to_int if c in PPG_INTS else to_str if c in PPG_STRS else to_float) for c in header]
    schema += [('season_start_year', to_int), ('season_label', to_str), ('is_combined_total', to_bool)]
    kept = []

    def rows():
        for r in read_rows(path):
            if r['lg'] not in LEAGUES:
                continue
            y = int(r['season']) - 1  # NBA Stats labels a season by its end year
            r['season_start_year'], r['season_label'] = str(y), season_label(y)
            r['is_combined_total'] = 'true' if re.fullmatch(r'\dTM|TOT', r['team']) else 'false'
            kept.append(r)
            yield r
    L.load('player_season_stats', schema, rows())
    return kept


def load_team_season_map(L, path, game_names):
    schema = [('season', to_int), ('season_label', to_str), ('lg', to_str), ('team', to_str),
              ('abbreviation', to_str), ('playoffs', to_bool), ('team_id', to_int), ('match_method', to_str)]
    any_season = {}
    for (y, name), tid in game_names.items():
        any_season.setdefault(name, tid)

    def rows():
        for r in read_rows(path):
            if r['lg'] not in LEAGUES:
                continue
            y = int(r['season']) - 1
            r['season_label'] = season_label(y)
            name = r['team']
            if (y, name) in game_names:
                r['team_id'], r['match_method'] = game_names[(y, name)], 'name_and_season'
            elif name in any_season:
                r['team_id'], r['match_method'] = any_season[name], 'name_only'
            else:
                r['team_id'], r['match_method'] = '', 'unmatched'
            yield r
    L.load('team_season_map', schema, rows())


def norm_name(name):
    name = unicodedata.normalize('NFKD', name or '').encode('ascii', 'ignore').decode().lower()
    name = re.sub(r"[.'`,]", '', name).replace('-', ' ')
    name = re.sub(r'\b(jr|sr|ii|iii|iv|v)\b', '', name)
    return ' '.join(name.split())


def load_player_map(L, players, info_path, stats_rows):
    """NBA Database player.id -> NBA Stats player_id. Unresolved players stay unmatched."""
    years = {}
    for r in read_rows(info_path):
        if r['from_year'] and r['to_year']:
            # common_player_info uses the season's start year; NBA Stats uses the end year
            years[r['person_id']] = (int(float(r['from_year'])) + 1, int(float(r['to_year'])) + 1)
    stats = {}
    for r in stats_rows:
        lo, hi, _ = stats.get(r['player_id'], (9999, 0, r['player']))
        s = int(r['season'])
        stats[r['player_id']] = (min(lo, s), max(hi, s), r['player'])
    by_name = defaultdict(list)
    for sid, (lo, hi, name) in stats.items():
        by_name[norm_name(name)].append((sid, lo, hi))

    matches = {}
    for p in players:
        cands = by_name.get(norm_name(p['full_name']), [])
        span = years.get(p['id'])
        if span:
            overlap = [c for c in cands if c[1] <= span[1] and c[2] >= span[0]]
        else:
            overlap = []
        if len(cands) == 1 and (not span or overlap):
            matches[p['id']] = (cands[0][0], 'name_unique')
        elif len(overlap) == 1:
            matches[p['id']] = (overlap[0][0], 'name_and_career_years')
        elif not cands:
            matches[p['id']] = ('', 'unmatched_no_name')
        else:
            matches[p['id']] = ('', 'unmatched_ambiguous')
    used = defaultdict(list)
    for pid, (sid, _) in matches.items():
        if sid:
            used[sid].append(pid)
    for sid, pids in used.items():
        if len(pids) > 1:  # two database players claimed one stats player: leave both unmatched
            for pid in pids:
                matches[pid] = ('', 'unmatched_ambiguous')

    schema = [('nba_player_id', to_int), ('stats_player_id', to_str), ('full_name', to_str),
              ('match_method', to_str)]
    L.load('player_map', schema, ({'nba_player_id': p['id'], 'stats_player_id': matches[p['id']][0],
                                   'full_name': p['full_name'], 'match_method': matches[p['id']][1]}
                                  for p in players))
    matched = sum(1 for s, _ in matches.values() if s)
    print(f'  player_map: {matched:,} of {len(players):,} database players matched to NBA Stats')


def create_app_tables(L):
    """Tables the workload writes to (statements 8 and 10). Created once, never truncated by the seed."""
    L.create_empty('player_projection', '''
        stats_player_id STRING NOT NULL, projected_season INT64 NOT NULL, based_on_seasons INT64,
        pts_per_game FLOAT64, trb_per_game FLOAT64, ast_per_game FLOAT64, created_at TIMESTAMP''')
    L.create_empty('team_projection', '''
        team_id INT64 NOT NULL, season_year INT64 NOT NULL, added_player_id STRING NOT NULL,
        replaced_player_id STRING, current_pts FLOAT64, projected_pts FLOAT64, created_at TIMESTAMP''')
    for t in ('player_projection', 'team_projection'):
        L.counts[t] = L.client.get_table(f'{L.project}.{DATASET}.{t}').num_rows


def declare_keys(client, project, location):
    sql = (ROOT / 'sql' / 'keys.sql').read_text().replace('cmpe138_project.', f'`{project}`.cmpe138_project.')
    for stmt in [s.strip() for s in sql.split(';')]:
        if stmt and not all(line.strip().startswith('--') or not line.strip() for line in stmt.splitlines()):
            client.query(stmt, location=location).result()
    print('Keys declared from sql/keys.sql (PRIMARY KEY / FOREIGN KEY ... NOT ENFORCED)')


def check(client, project, expected):
    print('BigQuery row counts (table metadata, no query bytes):')
    ok = True
    for t in sorted(expected):
        n = client.get_table(f'{project}.{DATASET}.{t}').num_rows
        status = 'OK' if n == expected[t] else f'MISMATCH (source {expected[t]:,})'
        ok &= n == expected[t]
        print(f'  {project}.{DATASET}.{t}: {n:,} rows  {status}')
    if not ok:
        raise SystemExit('Row counts do not match the source')


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--project', default=os.environ.get('GOOGLE_CLOUD_PROJECT'))
    p.add_argument('--location', default=os.environ.get('BQ_LOCATION', 'US'))
    p.add_argument('--source-dir', help='folder holding pre-downloaded NBA Database csv files (v238)')
    p.add_argument('--stats-dir', help='folder holding pre-downloaded NBA Stats csv files (v57)')
    p.add_argument('--skip-play-by-play', action='store_true',
                   help='reload everything except the 2 GB play_by_play table (it must already exist)')
    args = p.parse_args()
    if not args.project:
        p.error('Set GOOGLE_CLOUD_PROJECT or pass --project')

    f = lambda name: source_file(args, NBA_DB, f'csv/{name}', args.source_dir)  # noqa: E731
    s = lambda name: source_file(args, NBA_STATS, name, args.stats_dir)  # noqa: E731

    client = bigquery.Client(project=args.project)
    ds = bigquery.Dataset(f'{args.project}.{DATASET}')
    ds.location = args.location
    ds = client.create_dataset(ds, exists_ok=True)

    with tempfile.TemporaryDirectory() as tmp:
        L = Loader(client, args.project, ds.location, tmp)
        load_team(L, f('team.csv'))
        players = load_player(L, f('player.csv'))
        game_names = load_game(L, f('game.csv'))
        load_combine(L, f('draft_combine_stats.csv'))
        stats_rows = load_player_season_stats(L, s('Player Per Game.csv'))
        load_team_season_map(L, s('Team Abbrev.csv'), game_names)
        load_player_map(L, players, f('common_player_info.csv'), stats_rows)
        if args.skip_play_by_play:
            L.counts['play_by_play'] = client.get_table(f'{args.project}.{DATASET}.play_by_play').num_rows
        else:
            load_play_by_play(L, f('play_by_play.csv'))
        create_app_tables(L)

    declare_keys(client, args.project, ds.location)
    check(client, args.project, L.counts)


if __name__ == '__main__':
    # NOTE(Khanh): Very good
    main()
