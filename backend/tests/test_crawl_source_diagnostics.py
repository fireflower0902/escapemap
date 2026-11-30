from app.crawl_diagnostics import describe_response, diagnose_source

def test_hosting_expiration_is_not_empty_calendar():
    c = {'status':200}
    describe_response(c,b'<title>Expired</title>','https://hostinfo.cafe24.com/serviceExpire/expiration.html?private=not-retained')
    assert '?' not in c['response_path']
    assert diagnose_source({'http_calls':[c], 'slots':0})['category'] == 'hosting_expired'

def test_access_denied_html_with_success_http_is_reported():
    c = {'status':200}
    describe_response(c,'<html><script>alert("해외 IP 접근이 제한됩니다");</script></html>'.encode(),'https://example.com/calendar')
    assert diagnose_source({'http_calls':[c], 'slots':0})['category'] == 'access_restricted'

def test_json_does_not_retain_raw_response_or_notice():
    c={}
    describe_response(c,b'{"token":"not-for-diagnostics"}','https://example.com/calendar?token=not-for-diagnostics')
    assert 'not-for-diagnostics' not in str(c)

def test_http_error_and_empty_calendar_are_distinct():
    assert diagnose_source({'http_calls':[{'status':404}]})['category']=='endpoint_missing'
    assert diagnose_source({'http_calls':[{'status':200}],'slots':0})['category']=='empty_calendar'


def test_http_200_human_verification_is_not_a_parser_failure():
    c = {'status':200}
    describe_response(c,'<html>자동등록방지를 위해 보안절차를 거치고 있습니다. Please prove that you are human.</html>'.encode(),'https://example.com/calendar')
    assert diagnose_source({'http_calls':[c], 'slots':0})['category'] == 'human_verification'
