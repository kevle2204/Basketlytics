"""Build report/phase2-report.html (and .pdf via headless Chrome) from the measurements in results/.

Every number in the report comes from results/*.json (written by src/run_workload.py) or from
table metadata (the same numbers as the console's Details tab), so the tables agree with each other.
"""
import html
import json
import os
import statistics
import subprocess
import sys
from pathlib import Path

from google.cloud import bigquery

ROOT = Path(__file__).resolve().parent.parent
R = lambda name: json.loads((ROOT / 'results' / f'{name}.json').read_text())  # noqa: E731
sys.path.insert(0, str(ROOT / 'report'))
from narrative import NARRATIVE, MEMBERS, REPO_URL, TAG, SPEND_LINE, OWNERSHIP, AI_DISCLOSURE  # noqa: E402

MIB = 1024 ** 2
TIB = 1024 ** 4
PRICE_PER_TIB = 6.25  # on-demand, US multi-region

# Statement id -> (times per day, who runs it and why that many)
FREQ = {
    'Q1': (40, 'Analysts on the "Physical profile" page; league-wide answer, viewed a few times an hour.'),
    'Q2': (40, 'Shown beside Q1 on the same page, so the same 40 views.'),
    'Q3': (2000, 'The team page opens on quarter-by-quarter offense: ~65 views per team x 30 teams.'),
    'Q4': (2000, 'Defense panel loads with offense on every team-page view, so the same 2,000.'),
    'Q5': (600, 'Fouls tab on the team page; we assume ~30% of team-page visitors open it.'),
    'Q6': (40, 'Age-vs-scoring chart on the analysis page, same audience as Q1.'),
    'Q7': (3000, 'Player career page, the most common search; fans look up players more than teams.'),
    'Q8': (300, '"Project next season" button, pressed on ~10% of player-page views.'),
    'Q9': (1000, 'Home-vs-away tab, opened by about half of team-page visitors.'),
    'Q10': (200, 'Trade-scenario tool, used by a smaller group of analysts and fans.'),
    'Q11': (500, 'Season efficiency leaderboard on the home page.'),
}
REFRESH_PER_DAY = 1  # team_quarter_stats is rebuilt nightly after the data load

TABLES = [
    ('team', 'one NBA franchise (current identity)', 'id'),
    ('player', 'one player in the NBA Database', 'id'),
    ('game', 'one game, with home and away box-score totals', 'game_id'),
    ('play_by_play', 'one event in a game (shot, foul, rebound ...)', '(game_id, eventnum)'),
    ('draft_combine_stats', "one player's combine record for one year", '(player_id, season)'),
    ('player_season_stats', "one player's per-game stats for one team in one season, or a combined total (is_combined_total)", '(player_id, season, team)'),
    ('team_season_map', 'one NBA Stats team abbreviation in one season, mapped to team.id', '(season, abbreviation)'),
    ('player_map', 'one NBA Database player, with the matching NBA Stats id or none', 'nba_player_id'),
    ('player_projection', 'one stored projection of a player\'s next season (written by Q8)', '(stats_player_id, projected_season, created_at)'),
    ('team_projection', 'one stored trade scenario (written by Q10)', '(team_id, season_year, added_player_id, created_at)'),
    ('play_by_play_tuned', 'tuning.sql: play_by_play + season columns, partitioned / clustered', '(game_id, eventnum)'),
    ('team_quarter_stats', 'tuning.sql: one team in one period of one game (summary)', '(game_id, team_id, period)'),
    ('game_tuned', 'tuning.sql: game, partitioned by season, clustered by team ids', 'game_id'),
]


def e(x):
    return html.escape(str(x))


def mb(b):
    return '' if b is None else f'{b / 1e6:,.1f} MB'


def gb(b):
    return f'{b / 1e9:,.2f} GB'


def ms(x):
    return f'{x:,.0f} ms'


def table(headers, rows, cls=''):
    h = ''.join(f'<th>{e(c)}</th>' for c in headers)
    body = ''.join('<tr>' + ''.join(f'<td>{c}</td>' for c in r) + '</tr>' for r in rows)
    return f'<table class="{cls}"><thead><tr>{h}</tr></thead><tbody>{body}</tbody></table>'


def billed_min(b):
    return max(b, 10 * MIB) if b else 0


def plan_table(stmt):
    rows = []
    for st in stmt['runs'][-1].get('plan', []):
        joins = [sub for s in st['steps'] for sub in s['substeps'] if 'JOIN' in sub.upper()]
        reads = [sub for s in st['steps'] if s['kind'] == 'READ' for sub in s['substeps'] if sub.upper().startswith('FROM')]
        rows.append([e(st['name']), f"{int(st['records_read'] or 0):,}", f"{int(st['records_written'] or 0):,}",
                     mb(int(st['shuffle_output_bytes'] or 0)), f"{int(st['slot_ms'] or 0):,}",
                     e('; '.join(reads + joins)[:160])])
    return table(['Stage', 'Records read', 'Records written', 'Shuffle out', 'Slot ms', 'Reads / join'], rows, 'small')


def main():
    before, after, tuning, keys = R('before'), R('after'), R('tuning'), R('key_checks')
    client = bigquery.Client(project=os.environ.get('GOOGLE_CLOUD_PROJECT', 'cmpe138-project-1'))
    project = client.project
    ids = [f'Q{i}' for i in range(1, 12)]
    N = NARRATIVE
    out = []
    w = out.append

    # ---------------------------------------------------------------- cover
    w(f'<h1>Basketlytics &mdash; Phase 2 report</h1>')
    w(f'<p class="cover"><b>Team:</b> {", ".join(MEMBERS)}<br><b>Repository:</b> <a href="{REPO_URL}">{REPO_URL}</a>'
      f'<br><b>Tag:</b> <code>{TAG}</code><br><b>BigQuery dataset:</b> <code>{project}.cmpe138_project</code> (US)</p>')
    w(f'<p>{N["intro"]}</p>')

    # ---------------------------------------------------------------- Part A
    w('<h2>Part A. The build</h2><h3>The tables</h3>')
    rows, total = [], 0
    for name, what, key in TABLES:
        t = client.get_table(f'{project}.cmpe138_project.{name}')
        total += t.num_bytes
        extra = []
        if t.range_partitioning:
            extra.append('partitioned: season_year')
        if t.clustering_fields:
            extra.append('clustered: ' + ', '.join(t.clustering_fields))
        rows.append([f'<code>{name}</code>', e(what) + (f'<br><i>{e("; ".join(extra))}</i>' if extra else ''),
                     f'<code>{e(key)}</code>', f'{t.num_rows:,}', mb(t.num_bytes)])
    rows.append(['<b>Total</b>', '', '', '', f'<b>{gb(total)}</b>'])
    w(table(['Table', 'One row is', 'Key', 'Rows', 'Size (logical)'], rows))
    w(f'<p>{N["tables_moved"]}</p>')

    w('<h3>The keys</h3>')
    w(f'<p>{N["keys_intro"]}</p>')
    krows = []
    for kid, r in keys.items():
        if not kid.startswith('K_'):
            continue
        row = r['runs'][-1]['rows'][0]
        dup = row['row_count'] - row['distinct_keys']
        krows.append([f'<code>{e(row["tbl"])}</code>', f'{row["row_count"]:,}', f'{row["distinct_keys"]:,}',
                      'none' if dup == 0 else f'<b>{dup:,} duplicate rows</b>'])
    w(table(['Table', 'COUNT(*)', 'COUNT(DISTINCT key)', 'Duplicates'], krows))
    frows = []
    for kid, r in keys.items():
        if kid.startswith('F_'):
            row = r['runs'][-1]['rows'][0]
            frows.append([f'<code>{e(row.pop("fk"))}</code>', e(', '.join(f'{k} = {v:,}' for k, v in row.items()))])
    w(table(['Foreign key (not enforced)', 'Orphan check'], frows))
    w(f'<p>{N["keys_findings"]}</p>')
    w('<h3>The seed</h3>')
    w(f'<p>{N["seed"]}</p>')

    # ---------------------------------------------------------------- Part B
    w('<h2>Part B. The workload</h2>')
    w(f'<p>{N["workload_intro"]}</p>')
    brows = []
    for q in ids:
        s = before[q]
        kind = 'INSERT (change)' if s['sql'].lstrip().upper().startswith('INSERT') else 'SELECT'
        brows.append([q, e(s['title']), kind, f'{FREQ[q][0]:,}', e(FREQ[q][1])])
    w(table(['#', 'Statement (workload.sql)', 'Type', 'Runs / day', 'Who runs it and why that many'], brows))
    w(f'<p>{N["workload_changed"]}</p>')

    # ---------------------------------------------------------------- Part C
    w('<h2>Part C. The analysis</h2>')
    w('<h3>Step 2. Cost each statement (before design)</h3>')
    w(f'<p>{N["step2"]}</p>')
    rows = []
    for q in ids:
        s = before[q]
        r1 = s['runs'][0]
        rows.append([q, mb(s['estimate_bytes']), mb(r1['bytes_processed']), mb(r1['bytes_billed']),
                     ms(r1['elapsed_ms']), f"{s['max_bytes_billed'] / 1e9:g} GB"])
    w(table(['#', 'Estimate (dry run)', 'Processed', 'Billed', 'Elapsed (1st run)', 'max bytes billed'], rows))

    w('<h3>Step 3. Multiply by frequency and total</h3>')
    rows, tot_p, tot_b = [], 0, 0
    for q in sorted(ids, key=lambda q: -before[q]['bytes_processed'] * FREQ[q][0]):
        p = before[q]['bytes_processed'] * FREQ[q][0]
        b = before[q]['bytes_billed'] * FREQ[q][0]
        tot_p += p
        tot_b += b
        rows.append([q, mb(before[q]['bytes_processed']), f'{FREQ[q][0]:,}', gb(p), gb(b)])
    before_tot_p, before_tot_b = tot_p, tot_b
    for r in rows:
        r.insert(4, f'{float(r[3].split()[0].replace(",", "")) * 1e9 / tot_p * 100:.1f}%')
    rows.append(['<b>Total</b>', '', '', f'<b>{gb(tot_p)}</b>', '100%', f'<b>{gb(tot_b)}</b>'])
    w(table(['#', 'Bytes / call', 'Calls / day', 'Bytes / day', 'Share', 'Billed / day (measured)'], rows))
    w(f'<p>At ${PRICE_PER_TIB}/TiB on-demand that is <b>${tot_b / TIB * PRICE_PER_TIB:,.2f} per day</b> '
      f'(${tot_b / TIB * PRICE_PER_TIB * 30:,.0f} per 30 days) before tuning. {N["step3"]}</p>')

    w('<h3>Step 4. Proposed changes</h3>')
    w(N['step4'])

    w('<h3>Step 5. Re-price the after design, writes included</h3>')
    rows, tot_p, tot_b = [], 0, 0
    for q in sorted(ids, key=lambda q: -after[q]['bytes_processed'] * FREQ[q][0]):
        p = after[q]['bytes_processed'] * FREQ[q][0]
        b = after[q]['bytes_billed'] * FREQ[q][0]
        tot_p += p
        tot_b += b
        rows.append([q, mb(after[q]['estimate_bytes']), mb(after[q]['bytes_processed']), f'{FREQ[q][0]:,}', gb(p), gb(b)])
    refresh = tuning['T2']['bytes_processed']
    rows.append(['T2 refresh', mb(tuning['T2']['estimate_bytes']), mb(refresh), f'{REFRESH_PER_DAY}',
                 gb(refresh * REFRESH_PER_DAY), gb(tuning['T2']['bytes_billed'] * REFRESH_PER_DAY)])
    tot_p += refresh * REFRESH_PER_DAY
    tot_b += tuning['T2']['bytes_billed'] * REFRESH_PER_DAY
    rows.append(['<b>Total</b>', '', '', '', f'<b>{gb(tot_p)}</b>', f'<b>{gb(tot_b)}</b>'])
    after_tot_p, after_tot_b = tot_p, tot_b
    w(table(['#', 'Estimate', 'Bytes / call', 'Calls / day', 'Bytes / day', 'Billed / day'], rows))
    one_time = sum(tuning[t]['bytes_processed'] for t in ('T1', 'T2', 'T3'))
    trow = [[t, e(tuning[t]['title'][:90]), mb(tuning[t]['estimate_bytes']), mb(tuning[t]['bytes_processed']),
             mb(tuning[t]['bytes_billed']), ms(tuning[t]['runs'][0]['elapsed_ms'])] for t in ('T1', 'T2', 'T3')]
    w('<p><b>What the changes cost.</b> One-time rebuild (tuning.sql, measured):</p>')
    w(table(['', 'Statement', 'Estimate', 'Processed', 'Billed', 'Elapsed'], trow))
    wr = []
    for q in ('Q8', 'Q10'):
        wr.append([q, mb(before[q]['bytes_processed']), mb(after[q]['bytes_processed']),
                   mb(before[q]['reset']['bytes_processed']) if before[q].get('reset') else ''])
    w('<p><b>Change statements before and after</b> (INSERT pays only for what it reads; the DELETE is the reset '
      'we run between measurements, not part of the workload):</p>')
    w(table(['#', 'INSERT before', 'INSERT after', 'Reset DELETE'], wr))
    w(f'<p><b>Total per day:</b> {gb(before_tot_p)} processed before vs. {gb(after_tot_p)} after, including the nightly '
      f'refresh ({(1 - after_tot_p / before_tot_p) * 100:.1f}% less). Billed: {gb(before_tot_b)} vs. {gb(after_tot_b)} '
      f'(${before_tot_b / TIB * PRICE_PER_TIB:,.2f} vs. ${after_tot_b / TIB * PRICE_PER_TIB:,.2f} per day). '
      f'The one-time rebuild ({gb(one_time)}) is repaid in '
      f'{one_time / max(before_tot_b - after_tot_b, 1) * 24 * 60:,.1f} minutes of the workload\'s savings. {N["step5"]}</p>')

    w('<h3>Step 6. Measure (query cache off)</h3>')
    w(f'<p>{N["step6_intro"]}</p>')
    rows = []
    for q in ids:
        b, a = before[q], after[q]
        tuned = 'TUNED' in a['title'] or q in N['tuned_ids']
        bt = ' / '.join(f"{r['elapsed_ms']:,}" for r in b['runs'])
        at = ' / '.join(f"{r['elapsed_ms']:,}" for r in a['runs'])
        rows.append([q + (' *' if tuned else ''), mb(b['bytes_processed']), mb(a['bytes_processed']),
                     ms(b['median_elapsed_ms']), ms(a['median_elapsed_ms']), bt, at])
    w(table(['#', 'Bytes before', 'Bytes after', 'Median before', 'Median after', 'Runs before (ms)', 'Runs after (ms)'], rows))
    w('<p>* = a statement a change was aimed at. Every statement has three runs on each design; the median is reported.</p>')
    dom = N['plan_stmt']
    w(f'<h4>Query plan of the most expensive statement ({dom}), before</h4>')
    w(f'<p class="small">Job <code>{before[dom]["runs"][-1]["job_id"]}</code></p>')
    w(plan_table(before[dom]))
    w(f'<h4>{dom} after</h4>')
    w(f'<p class="small">Job <code>{after[dom]["runs"][-1]["job_id"]}</code></p>')
    w(plan_table(after[dom]))
    w(f'<p>{N["plan_words"]}</p>')
    shots = [(f, cap) for f, cap in (('img/q3_before.png', f'Q3 before, job {before[dom]["runs"][-1]["job_id"]}'),
                                     ('img/q3_after.png', f'Q3 after, job {after[dom]["runs"][-1]["job_id"]}'))
             if (ROOT / 'report' / f).exists()]
    if shots:
        w('<p><b>Execution graph screenshots (BigQuery console).</b></p>')
        for f, cap in shots:
            w(f'<p class="small">{e(cap)}</p><img src="{f}">')
    else:
        w(N.get('plan_screens', ''))

    # ---------------------------------------------------------------- Part D
    w('<h2>Part D. What the numbers say</h2>')
    for k, title in (('d1', 'Which statement dominated, before and after?'),
                     ('d2', 'Where was the estimate furthest from the measurement?'),
                     ('d3', 'An assumption that could be wrong')):
        w(f'<h4>{title}</h4><p>{N[k]}</p>')

    # ---------------------------------------------------------------- Part E
    w('<h2>Part E. Team, spend and tools</h2>')
    w(f'<p><b>Spend.</b> {SPEND_LINE}</p>')
    w('<p><b>Who did what.</b></p>' + table(['Member', 'Owns'], [[e(m), e(o)] for m, o in OWNERSHIP]))
    w(f'<p><b>AI disclosure.</b> {AI_DISCLOSURE}</p>')
    w('<p><b>Credentials.</b> None in the repository or its history: the code uses Application Default '
      'Credentials, and .gitignore excludes key files, .env and the local data/ folder.</p>')

    css = '''body{font-family:-apple-system,Helvetica,Arial,sans-serif;font-size:10.5pt;line-height:1.4;margin:0 6mm}
h1{font-size:20pt;margin-bottom:4px}h2{font-size:14pt;border-bottom:1px solid #999;margin-top:22px;page-break-after:avoid}
h3{font-size:12pt;margin-bottom:4px;page-break-after:avoid}h4{font-size:11pt;margin-bottom:2px;page-break-after:avoid}
table{border-collapse:collapse;width:100%;margin:6px 0 10px;font-size:9pt;page-break-inside:auto}
tr{page-break-inside:avoid}th,td{border:1px solid #bbb;padding:3px 5px;vertical-align:top;text-align:left}
th{background:#eee}table.small{font-size:8pt}.small{font-size:8.5pt}code{font-size:8.5pt}.cover{font-size:11pt}
img{max-width:100%;border:1px solid #ccc}'''
    doc = f'<!doctype html><html><head><meta charset="utf-8"><title>phase2-report</title><style>{css}</style></head><body>{"".join(out)}</body></html>'
    rep = ROOT / 'report'
    (rep / 'phase2-report.html').write_text(doc)
    chrome = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
    if Path(chrome).exists():
        subprocess.run([chrome, '--headless', '--disable-gpu', '--no-pdf-header-footer',
                        f'--print-to-pdf={rep / "phase2-report.pdf"}', str(rep / 'phase2-report.html')],
                       check=True, capture_output=True)
        print('wrote report/phase2-report.pdf')
    print('wrote report/phase2-report.html')


if __name__ == '__main__':
    # NOTE(Khanh): excellent
    main()
