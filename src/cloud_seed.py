"""Run src/seed.py inside Google Cloud Build, for members whose upload speed is too slow for the
2 GB play_by_play load. Kaggle -> Cloud Build -> BigQuery stays on Google's network.

The seed's code is packed into the build config itself (no Cloud Storage bucket needed).
Needs the Cloud Build API enabled; the build's default service account must be able to write
BigQuery (the default compute service account has Editor in a new project).
    python src/cloud_seed.py [--project ID]
"""
import argparse
import base64
import io
import json
import os
import subprocess
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILES = ['src/seed.py', 'sql/keys.sql', 'requirements.txt']


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--project', default=os.environ.get('GOOGLE_CLOUD_PROJECT'))
    args = p.parse_args()
    if not args.project:
        p.error('Set GOOGLE_CLOUD_PROJECT or pass --project')
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode='w:gz') as t:
        for f in FILES:
            t.add(ROOT / f, arcname=f)
    b64 = base64.b64encode(buf.getvalue()).decode()
    chunks = [b64[i:i + 9000] for i in range(0, len(b64), 9000)]  # Cloud Build: 10,000 chars per arg
    script = ('set -e; printf %s "$@" | base64 -d | tar xz; pip install -q -r requirements.txt; '
              'python src/seed.py --project "$PROJECT_ID"')
    config = {'steps': [{'name': 'python:3.12-slim', 'entrypoint': 'bash', 'args': ['-c', script, 'seed'] + chunks}],
              'timeout': '3600s', 'options': {'machineType': 'E2_HIGHCPU_8', 'logging': 'CLOUD_LOGGING_ONLY'}}
    with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False) as f:
        json.dump(config, f)
    subprocess.run(['gcloud', 'services', 'enable', 'cloudbuild.googleapis.com', f'--project={args.project}'], check=True)
    subprocess.run(['gcloud', 'builds', 'submit', '--no-source', '--config', f.name, f'--project={args.project}'], check=True)


if __name__ == '__main__':
    # NOTE(Khanh): good code
    main()
