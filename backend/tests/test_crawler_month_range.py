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


def test_monthly_events_outside_requested_week_cannot_count_as_success():
    from types import SimpleNamespace
    from scripts.check_crawlers import limit_schedule_range
    store=SimpleNamespace(data={'schedules':{'2026-11-30':{},'2026-12-06':{},'2026-12-07':{},'invalid-date':{}}})
    limit_schedule_range(store,date(2026,11,30),6)
    assert set(store.data['schedules'])=={'2026-11-30','2026-12-06','invalid-date'}
