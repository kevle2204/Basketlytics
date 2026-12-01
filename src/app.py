"""Basketlytics: a small local web page over the cmpe138_project BigQuery dataset.

Start it (from the repository root, with the venv active and GOOGLE_CLOUD_PROJECT set):

    python src/app.py

then open http://127.0.0.1:5138 (it opens a browser tab itself unless --no-browser).

Every question page shows the dry-run estimate BEFORE anything runs; pressing Run executes the
statement with the query cache off and maximum_bytes_billed = 1,000,000,000, and shows the rows
plus the bytes processed / billed. Q8 and Q10 are the two changes (INSERTs); their pages show the
table they write to before and after. The Reset page empties those two tables again.
"""
import argparse
import re
import threading
import webbrowser

from flask import Flask, redirect, render_template, request, url_for

import bq
from queries import GROUPS, PLAYERS_SQL, QUESTIONS, TEAMS_SQL

DEFAULTS = {'team': 1610612744, 'season': 2015, 'player': 201939, 'incoming': 2544}  # GSW, 2015-16, Curry, LeBron

app = Flask(__name__)
state = {}  # project, client, lookups


def lookups():
    """Teams and matched players for the pickers; loaded once per app start."""
    if 'teams' not in state:
        c = state['client']
        state['teams'] = [dict(r.items()) for r in c.query(TEAMS_SQL).result()]
        players = [dict(r.items()) for r in c.query(PLAYERS_SQL).result()]
        state['players'] = players
        state['player_by_id'] = {p['id']: p for p in players}
    return state


def season_label(y):
    return f'{y}-{str(y + 1)[-2:]}'


def player_label(pid):
    p = state['player_by_id'].get(pid)
    return f"{p['full_name']} ({pid})" if p else str(pid)


def parse_player(text, fallback):
    """'Stephen Curry (201939)' -> 201939; also accepts a bare id or an exact name."""
    text = (text or '').strip()
    m = re.search(r'\((\d+)\)\s*$', text) or re.fullmatch(r'(\d+)', text)
    if m and int(m.group(1)) in state['player_by_id']:
        return int(m.group(1))
    for p in state['players']:
        if p['full_name'].lower() == text.lower():
            return p['id']
    return fallback


def read_inputs(question, source):
    """Picker values from the form / query string, falling back to the Phase 2 examples."""
    vals = {}
    if 'team' in question['params']:
        try:
            vals['team'] = int(source.get('team', DEFAULTS['team']))
        except ValueError:
            vals['team'] = DEFAULTS['team']
    if 'season' in question['params']:
        try:
            s = int(source.get('season', DEFAULTS['season']))
        except ValueError:
            s = DEFAULTS['season']
        vals['season'] = s if s in question['seasons'] else DEFAULTS['season']
    for key in ('player', 'incoming'):
        if key in question['params']:
            vals[key] = parse_player(source.get(key), DEFAULTS[key])
    return vals


def sql_params(question, vals):
    """Interface values -> the statement's @parameters."""
    p = {}
    if 'team' in vals:
        p['team_id'] = vals['team']
    if 'season' in vals:
        if '@season' in question['sql']:
            p['season'] = vals['season']
        if '@stats_season' in question['sql']:
            p['stats_season'] = vals['season'] + 1  # NBA Stats labels a season by its end year
    if 'player' in vals:
        p['player_id'] = vals['player']
    if 'incoming' in vals:
        p['incoming_id'] = state['player_by_id'][vals['incoming']]['stats_player_id']
    return p


def safe(fn, *args, **kw):
    try:
        return fn(*args, **kw), None
    except Exception as e:  # noqa: BLE001 - shown on the page instead of a stack trace
        return None, str(getattr(e, 'message', None) or e).splitlines()[0][:500]


@app.context_processor
def common():
    return {'groups': GROUPS, 'questions': QUESTIONS, 'project': state.get('project'),
            'mb': bq.mb, 'season_label': season_label, 'dataset': bq.DATASET}


@app.route('/')
def home():
    return render_template('home.html')


@app.route('/q/<qid>', methods=['GET', 'POST'])
def question(qid):
    qn = QUESTIONS.get(qid.upper())
    if not qn:
        return redirect(url_for('home'))
    lookups()
    source = request.form if request.method == 'POST' else request.args
    vals = read_inputs(qn, source)
    params = sql_params(qn, vals)

    changing = qn['kind'] == 'change' and request.method == 'POST'
    # The estimate is always taken first (dry run, free): it is what Run / the change button will read.
    est, est_error = safe(bq.estimate, state['client'], qn['sql'], params)

    result = error = before = None
    view = view_error = None
    if changing:
        # Change statements run only on POST (the button), between two runs of the view query,
        # so the page shows the table the INSERT writes to before and after the change.
        before, view_error = safe(bq.run, state['client'], qn['view'], label=f'{qid}_before')
        result, error = safe(bq.run, state['client'], qn['sql'], params, label=qid)
    elif qn['kind'] == 'select' and source.get('run'):
        result, error = safe(bq.run, state['client'], qn['sql'], params, label=qid)
    if qn['view']:
        view, view_error = safe(bq.run, state['client'], qn['view'], label=f'{qid}_after' if changing else f'{qid}_view')

    return render_template(
        'question.html', q=qn, vals=vals, params=params, est=est, est_error=est_error,
        result=result, error=error or est_error, view=view, before=before, view_error=view_error,
        teams=state['teams'], players=state['players'], player_label=player_label, changed=changing)


@app.route('/reset', methods=['GET', 'POST'])
def reset():
    deleted = error = None
    if request.method == 'POST':
        deleted, error = safe(bq.reset, state['client'])
    counts = bq.row_counts(state['client'], state['project'])
    return render_template('reset.html', counts=counts, deleted=deleted, error=error,
                           all_ok=all(c['ok'] for c in counts))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--project', help='defaults to $GOOGLE_CLOUD_PROJECT')
    p.add_argument('--port', type=int, default=5138)
    p.add_argument('--no-browser', action='store_true')
    args = p.parse_args()
    state['project'] = bq.project_id(args.project)
    state['client'] = bq.make_client(state['project'])

    print(f'Basketlytics: project {state["project"]}, dataset {bq.DATASET}. Checking tables ...', flush=True)
    counts = bq.row_counts(state['client'], state['project'])
    missing = [c['table'] for c in counts if c['rows'] is None]
    if missing:
        print(f'  missing tables: {", ".join(missing)}')
        if any(c['tuned'] for c in counts if c['rows'] is None):
            print('  Build the tuned tables first:  python src/reset.py --tuned')
        if any(not c['tuned'] for c in counts if c['rows'] is None):
            print('  Seed first:  python src/seed.py')
    lookups()
    print(f'  {len(state["teams"])} teams, {len(state["players"]):,} matched players loaded')

    url = f'http://127.0.0.1:{args.port}/'
    print(f'Open {url}   (Ctrl-C to stop)', flush=True)
    if not args.no_browser:
        threading.Timer(1.0, webbrowser.open, [url]).start()
    app.run(host='127.0.0.1', port=args.port, debug=False, threaded=True)


if __name__ == '__main__':
    main()
