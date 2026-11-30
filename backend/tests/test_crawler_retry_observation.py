from types import SimpleNamespace
from unittest.mock import patch
from urllib.request import Request, build_opener
from scripts import check_crawlers


class Response:
    status = 200
    def read(self): return b'<html>public calendar</html>'
    def geturl(self): return 'https://example.com/calendar'


def observe(second_body):
    def main():
        opener = build_opener()
        try:
            opener.open(Request('https://example.com/calendar', data=b'day=1')).read()
        except TimeoutError:
            pass
        opener.open(Request('https://example.com/calendar', data=second_body)).read()
    module = SimpleNamespace(main=main)
    with patch.dict('sys.modules', {'scripts.retry_probe':module}), patch('urllib.request.OpenerDirector.open',side_effect=[TimeoutError(),Response()]), patch.object(check_crawlers,'validate_store',return_value={'slots':1,'issues':[]}):
        return check_crawlers.run_one('retry_probe', all_branches=True)[0]


def test_recovered_exact_request_can_pass_with_retry_audit():
    check = observe(b'day=1')
    assert check['status']=='smoke_pass'
    assert check['http_calls'][0]['error']=='TimeoutError'
    assert check['http_calls'][0]['recovered'] is True


def test_other_date_response_does_not_clear_a_failed_date():
    check = observe(b'day=2')
    assert check['status']=='needs_review'
    assert not check['http_calls'][0].get('recovered')


def test_partial_calendar_with_human_verification_does_not_publish():
    class BarrierResponse(Response):
        def read(self): return '<html>Please prove that you are human.</html>'.encode()
    def main():
        build_opener().open(Request('https://example.com/calendar',data=b'day=2')).read()
    with patch.dict('sys.modules', {'scripts.retry_probe':SimpleNamespace(main=main)}), patch('urllib.request.OpenerDirector.open',return_value=BarrierResponse()), patch.object(check_crawlers,'validate_store',return_value={'slots':10,'issues':[]}):
        result,_=check_crawlers.run_one('retry_probe', all_branches=True)
    assert result['status']=='needs_review'
    assert result['source_failure']['category']=='human_verification'
