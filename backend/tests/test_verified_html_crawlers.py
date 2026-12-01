import json
from pathlib import Path
import pytest
from scripts.sync_verified_html_db import parse_page,SITES
from scripts.crawler_catalog import catalog_entry
from scripts.check_crawlers import MemoryStore

def html(day='2026-12-02',branch='S1',status='예약가능'):
 return f'<input name="H_Date" value="{day}"><input name="JIJEM" value="{branch}"><div class="reservTime"><h3>LUCID DREAM (자각몽)<b>공포 60분</b></h3><ul><li><span class="time">13:00</span><span>{status}</span></li></ul></div>'
def test_solver_date_branch_and_status_are_checked():
 result=parse_page(html(),SITES[0],'2026-12-02')
 assert result[0]['name']=='LUCID DREAM (자각몽)'
 assert result[0]['slots'][0]['status']=='available'
 assert 'H_Date=2026-12-02' in result[0]['slots'][0]['booking_url']
 for body in [html(day='2026-12-03'),html(branch='S2'),html(status='미정')]:
  with pytest.raises(ValueError):parse_page(body,SITES[0],'2026-12-02')
def test_full_does_not_have_a_booking_link():
 slot=parse_page(html(status='예약불가'),SITES[0],'2026-12-02')[0]['slots'][0]
 assert slot=={'time':'13:00','status':'full','booking_url':None}
def test_memory_seed_includes_verified_new_cafes():
 assert MemoryStore().collection('cafes').document('official_keyescape_25').get().exists
 assert not MemoryStore().collection('cafes').document('official_studioesc').get().to_dict()['is_active']
def test_static_catalog_includes_new_non_numeric_branch_ids():
 root=Path(__file__).resolve().parents[1]
 assert 'official_keyescape_25' in catalog_entry(root/'scripts/sync_keyescape_db.py')['cafe_ids']
 assert 'official_goldenkey_5' in catalog_entry(root/'scripts/sync_sinbiweb_db.py')['cafe_ids']


def test_escapers_uses_visible_catalog_and_canonical_names():
 from scripts.sync_escapers_new_db import canonical_response
 result=canonical_response({'data':[{'PK':1,'title':'인생낚시'},{'PK':2,'title':'테라포밍마스'}],'times':{'1':[{'time':'13:00:00'}],'2':[{'time':'14:00:00'}]}},2)
 assert result['data']==[{'PK':1,'title':'Fisherman'}]
 assert list(result['times'])==['1']


def test_new_sinbiweb_branches_reject_wrong_dates_and_branches():
 from datetime import date
 from scripts.sync_sinbiweb_db import _parse_page
 site={'verify_calendar':True,'s_zizum':5}
 for body in ['<input name="rev_days" value="2026-12-03">','<input name="rev_days" value="2026-12-02"><select name="s_zizum"><option selected value="6">wrong branch</option></select>']:
  with pytest.raises(ValueError):_parse_page(body,site,date(2026,12,2))
