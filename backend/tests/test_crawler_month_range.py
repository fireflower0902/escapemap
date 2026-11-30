from datetime import date
import pytest
from scripts.check_crawlers import months_for_range

@pytest.mark.parametrize('start,days,expected', [
    (date(2026,11,30),6,2),
    (date(2026,12,30),6,2),
    (date(2026,11,20),6,1),
    (date(2026,11,30),0,1),
    (date(2028,2,28),2,2),
])
def test_requested_days_include_next_month(start, days, expected):
    assert months_for_range(start, days) == expected
