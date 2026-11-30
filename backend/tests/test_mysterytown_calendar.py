from datetime import date
import pytest
from app.mysterytown_reservation import parse_calendar

SITE = {'s_zizum':2, 'calendar_branch_name':'미스테리인'}
URL = 'https://mysterytown.co.kr/layout/res/home.php?go=rev.main&s_type=A&s_zizum=2&rev_days=2026-12-01'
HTML = '''<input name="rev_days" value="2026-12-01"><input name="s_zizum" value="2"><div class="loca_sel">미스테리인</div><div class="thm_box"><div class="box"><p class="thm_tit">무료한 하루</p><img src="/file/theme/test.jpg"><ul class="time_list"><li><a href="home.php?go=rev.make&amp;crypt_data=abc" title="예약하기">10:05</a></li><li class="dead"><a>11:15</a></li></ul></div></div>'''

def test_exact_public_availability_and_link():
    rows = parse_calendar(HTML, SITE, date(2026,12,1), URL)
    assert rows[0]['theme_name'] == '무료한 하루'
    assert [s['status'] for s in rows[0]['slots']] == ['available','full']
    assert rows[0]['slots'][0]['booking_url'].endswith('home.php?go=rev.make&crypt_data=abc')
    assert rows[0]['slots'][1]['booking_url'] is None

@pytest.mark.parametrize('old,new', [('2026-12-01','2026-11-30'),('value="2"','value="1"'),('미스테리인','다이아에그'),('home.php?go=rev.make','https://example.com/home.php?go=rev.make'),('crypt_data=abc','other=abc'),('<li class="dead">','<li>'),('11:15','10:05')])
def test_rejects_mismatches_and_unknown_status(old,new):
    with pytest.raises(ValueError):
        parse_calendar(HTML.replace(old,new), SITE, date(2026,12,1), URL)
