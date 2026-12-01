import copy,json
from pathlib import Path
import pytest
from scripts.apply_verified_competitor_catalog import validate
PLAN=Path(__file__).resolve().parents[1]/'reports/competitors/recheck-2026-12-01/verified-plan.json'
def plan(): return json.loads(PLAN.read_text())
def test_official_plan():
    p=validate(plan())
    assert len(p['cafes'])==19
    assert sum(len(c['themes']) for c in p['cafes'])==75
@pytest.mark.parametrize('kind',['duplicate','long_title','bad_source','unverified_crawler'])
def test_rejects_unsafe_catalog(kind):
    p=plan();c=p['cafes'][0]
    if kind=='duplicate':p['cafes'].append(copy.deepcopy(c))
    if kind=='long_title':c['themes'][0]['name']='x'*121
    if kind=='bad_source':c['verification_sources']=['file:///tmp/source']
    if kind=='unverified_crawler':c['crawled']=True
    with pytest.raises(ValueError):validate(p)
