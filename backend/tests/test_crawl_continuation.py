import datetime as dt
import pytest
from scripts.continue_scheduled_crawl import next_start,dispatch_decision,continue_run,GitHub

SOURCE={'id':10,'head_branch':'main','status':'completed','conclusion':'success'}
JOBS=[{'started_at':'2030-01-01T00:00:00Z'},{'started_at':'2030-01-01T00:09:00Z'}]

@pytest.mark.parametrize('conclusion',['success','failure'])
def test_uses_actual_first_job_start_even_after_failure(conclusion):
 assert next_start({**SOURCE,'conclusion':conclusion},JOBS).isoformat()=='2030-01-01T00:10:00+00:00'

@pytest.mark.parametrize('change',[{'head_branch':'other'},{'status':'in_progress'},{'conclusion':'cancelled'}])
def test_never_continue_untrusted_incomplete_or_cancelled_source(change):
 with pytest.raises(ValueError):next_start({**SOURCE,**change},JOBS)


def test_missing_jobs_fails_instead_of_creating_tight_loop():
 with pytest.raises(ValueError):next_start(SOURCE,[])


def test_disabling_collection_stops_continuation():
 assert dispatch_decision(SOURCE,{'state':'disabled_manually'},[])=='workflow_disabled'


def test_newer_queued_completed_or_cancelled_run_prevents_duplicate_chain():
 for status in ['queued','in_progress','completed']:
  assert dispatch_decision(SOURCE,{'state':'active'},[{'id':11,'head_branch':'main','status':status}])=='newer_run_exists'
 assert dispatch_decision(SOURCE,{'state':'active'},[SOURCE])=='dispatch'


class Client:
 def __init__(self):self.posts=[]
 def request(self,path,payload=None):
  if payload is not None:self.posts.append((path,payload));return {'workflow_run_id':11}
  if '/jobs?' in path:return {'jobs':JOBS}
  if path.endswith('/runs/10'):return SOURCE
  if path.endswith('crawl.yml'):return {'state':'active'}
  return {'workflow_runs':[SOURCE]}


def test_waits_only_remaining_time_then_dispatches_one_main_seven_day_run():
 clock=[dt.datetime(2030,1,1,0,9,20,tzinfo=dt.timezone.utc)];waits=[];c=Client()
 def sleep(seconds):waits.append(seconds);clock[0]+=dt.timedelta(seconds=seconds)
 result=continue_run(c,10,now=lambda:clock[0],sleep=sleep)
 assert sum(waits)==40 and max(waits)<=30
 assert result['next_run_id']==11
 assert c.posts==[('/actions/workflows/crawl.yml/dispatches',{'ref':'main','inputs':{'days':'6'}})]


def test_slow_collection_does_not_wait_an_extra_ten_minutes():
 c=Client();result=continue_run(c,10,now=lambda:dt.datetime(2030,1,1,0,13,tzinfo=dt.timezone.utc),sleep=lambda n:pytest.fail('must not sleep'))
 assert result['wait_seconds']==0 and len(c.posts)==1


def test_repository_cannot_redirect_token_to_another_host():
 with pytest.raises(ValueError):GitHub('owner/repo/../../../outside','secret')


@pytest.mark.parametrize('status',['in_progress','queued'])
def test_inline_continuation_requires_all_collection_and_health_jobs_complete(status):
 run={**SOURCE,'status':status,'conclusion':None}
 jobs=[{'name':f'전국 수집 {i}','status':'completed','started_at':'2030-01-01T00:00:00Z'} for i in range(12)]
 jobs.append({'name':'전국 수집 결과 집계','status':'completed','started_at':'2030-01-01T00:09:00Z'})
 assert next_start(run,jobs,allow_running=True).minute==10
 for index in [0,12]:
  modified=[dict(j) for j in jobs];modified[index]['status']='in_progress'
  with pytest.raises(ValueError):next_start(run,modified,allow_running=True)
 with pytest.raises(ValueError):next_start(run,jobs)
 with pytest.raises(ValueError):next_start(run,jobs[1:],allow_running=True)
