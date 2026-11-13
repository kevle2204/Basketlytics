"""Print what src/run_workload.py measured: python src/show_results.py before [Q3 ...]"""
import json
import sys
from pathlib import Path

# NOTE(Khanh): looks good to me
data = json.loads((Path(__file__).resolve().parent.parent / 'results' / f'{sys.argv[1]}.json').read_text())
for sid, s in data.items():
    if len(sys.argv) > 2 and sid not in sys.argv[2:]:
        continue
    est = s['estimate_bytes']
    print(f"\n{sid}  {s['title'][:80]}")
    print(f"  estimate {est:,} B" if isinstance(est, int) else f"  estimate {est}")
    for i, r in enumerate(s['runs'], 1):
        print(f"  run {i}: processed {r['bytes_processed']:,} B  billed {r['bytes_billed']:,} B  "
              f"elapsed {r['elapsed_ms']:,} ms  cache_hit={r['cache_hit']}  job {r['job_id']}")
    for row in s['runs'][-1].get('rows', [])[:12]:
        print('   ', row)
