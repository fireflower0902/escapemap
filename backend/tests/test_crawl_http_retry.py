from unittest.mock import MagicMock, patch
from urllib.error import HTTPError
import pytest
from app.crawl_http import read_public_calendar


def test_timeout_retries_once_without_changing_request():
    req=object()
    response=MagicMock()
    response.__enter__.return_value.read.return_value=b'calendar'
    with patch('app.crawl_http.urlopen',side_effect=[TimeoutError(),response]) as op, patch('app.crawl_http.time.sleep') as wait:
        assert read_public_calendar(req)==b'calendar'
        assert op.call_count==2
        assert all(c.args==(req,) for c in op.call_args_list)
        wait.assert_called_once_with(1)

@pytest.mark.parametrize('code',[401,403,404,429])
def test_access_control_and_missing_paths_are_not_retried(code):
    error=HTTPError('https://example.com',code,'status',{},None)
    with patch('app.crawl_http.urlopen',side_effect=error) as op, patch('app.crawl_http.time.sleep') as wait:
        with pytest.raises(HTTPError): read_public_calendar(object())
        assert op.call_count==1
        wait.assert_not_called()

def test_retry_is_bounded():
    with patch('app.crawl_http.urlopen',side_effect=TimeoutError()) as op, patch('app.crawl_http.time.sleep'):
        with pytest.raises(TimeoutError): read_public_calendar(object())
        assert op.call_count==2
