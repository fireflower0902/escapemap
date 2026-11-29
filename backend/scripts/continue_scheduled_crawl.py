"""Continue collection through workflow_dispatch; cron remains a recovery trigger."""
import argparse
import datetime as dt
import json
import os
from pathlib import Path
import re
import time
import urllib.request

UTC=dt.timezone.utc

def timestamp(value):
    return dt.datetime.fromisoformat(value.replace('Z','+00:00'))

def next_start(run,jobs,interval_seconds=600,allow_running=False):
    allowed_status=('completed','in_progress','queued') if allow_running else ('completed',)
    if run.get('head_branch')!='main' or run.get('status') not in allowed_status or run.get('conclusion')=='cancelled':
        raise ValueError('완료된 main 수집만 후속 실행 가능')
    if run.get('status')!='completed':
        groups=[j for j in jobs if re.fullmatch(r'전국 수집 \d+',j.get('name',''))]
        health=[j for j in jobs if j.get('name')=='전국 수집 결과 집계']
        if len(groups)!=12 or not health or any(j.get('status')!='completed' for j in groups+health):
            raise ValueError('수집과 집계가 끝나기 전 후속 실행 금지')
    starts=[timestamp(j['started_at']) for j in jobs if j.get('started_at')]
    if not starts:raise ValueError('수집 시작 기록 누락')
    return min(starts)+dt.timedelta(seconds=interval_seconds)

def dispatch_decision(source,workflow,runs):
    if workflow.get('state')!='active':return 'workflow_disabled'
    if any(int(r['id'])>int(source['id']) and r.get('head_branch')=='main' for r in runs):
        return 'newer_run_exists'
    return 'dispatch'

class GitHub:
    def __init__(self,repository,token):
        if not re.fullmatch(r'[\w.-]+/[\w.-]+',repository):raise ValueError('잘못된 저장소')
        self.base='https://api.github.com/repos/'+repository
        self.token=token
    def request(self,path,payload=None):
        request=urllib.request.Request(self.base+path,
            data=json.dumps(payload).encode() if payload is not None else None,
            headers={'Authorization':'Bearer '+self.token,'Accept':'application/vnd.github+json',
                     'User-Agent':'bangpick-crawler-scheduler',
                     'X-GitHub-Api-Version':'2022-11-28','Content-Type':'application/json'},
            method='POST' if payload is not None else 'GET')
        with urllib.request.urlopen(request,timeout=25) as response:
            body=response.read()
            return json.loads(body) if body else {}

def continue_run(client,run_id,now=lambda:dt.datetime.now(UTC),sleep=time.sleep,allow_running=False):
    source=client.request('/actions/runs/'+str(run_id))
    jobs=client.request('/actions/runs/'+str(run_id)+'/jobs?per_page=100')['jobs']
    due=next_start(source,jobs,allow_running=allow_running)
    wait=max(0,(due-now()).total_seconds())
    while True:
        remaining=(due-now()).total_seconds()
        if remaining<=0:break
        sleep(min(30,remaining))
    workflow=client.request('/actions/workflows/crawl.yml')
    runs=client.request('/actions/workflows/crawl.yml/runs?branch=main&per_page=20')['workflow_runs']
    reason=dispatch_decision(source,workflow,runs)
    result={'source_run_id':run_id,'target_start_at':due.isoformat(),'wait_seconds':round(wait,2),'decision':reason}
    if reason=='dispatch':
        response=client.request('/actions/workflows/crawl.yml/dispatches',{'ref':'main','inputs':{'days':'6'}})
        result['next_run_id']=response.get('workflow_run_id')
    return result

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--run-id',type=int,required=True);parser.add_argument('--allow-running-source',action='store_true');parser.add_argument('--output',type=Path,default=Path('reports/scheduler/continuation.json'));args=parser.parse_args()
    result=continue_run(GitHub(os.environ['GITHUB_REPOSITORY'],os.environ['GH_TOKEN']),args.run_id,allow_running=args.allow_running_source)
    args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(result,ensure_ascii=False))
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'],'a') as stream:
            stream.write('# 다음 전국 수집 실행\n\n'+json.dumps(result,ensure_ascii=False,indent=2)+'\n')

if __name__=='__main__':
    try:main()
    except Exception as error:
        print('후속 실행 실패:',type(error).__name__,'HTTP',getattr(error,'code',None),'(인증값 출력 없음)')
        raise SystemExit(1)
