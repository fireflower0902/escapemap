"""Read-only isolated probes for an explicit reviewed manifest; no production DB access."""
import argparse
import concurrent.futures
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]

def main():
    p = argparse.ArgumentParser()
    p.add_argument('--manifest', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--shard', type=int, default=0)
    p.add_argument('--shards', type=int, default=1)
    args = p.parse_args()
    if not 0 <= args.shard < args.shards:
        p.error('Invalid shard')
    tasks = json.loads(args.manifest.read_text())[args.shard::args.shards]
    args.output.mkdir(parents=True, exist_ok=True)
    def run(task):
        script, cid = task['script'], task['cafe_id']
        dest = args.output / cid
        try:
            proc = subprocess.run([sys.executable, str(ROOT/'scripts/check_crawlers.py'), script,
                '--cafe-id', cid, '--days', '6', '--timeout', '150', '--output', str(dest)],
                cwd=ROOT, capture_output=True, text=True, timeout=180)
            path = dest / (script+'.json')
            result = json.loads(path.read_text()) if path.exists() else {'status': 'error', 'exit_code': proc.returncode}
        except subprocess.TimeoutExpired:
            result = {'status':'timeout', 'timeout_seconds':180}
        print(cid, script, result.get('status'), result.get('slots', 0), flush=True)
        return {**task, 'result': result}
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(run, tasks))
    (args.output/f'shard-{args.shard}.json').write_text(json.dumps(results, ensure_ascii=False, indent=2)+'\n')

if __name__ == '__main__':
    main()
