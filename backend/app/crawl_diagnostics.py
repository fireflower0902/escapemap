"""Bounded public-response diagnostics; never retain request queries, cookies, or raw pages."""
from html import unescape
import re
from urllib.parse import urlsplit
from bs4 import BeautifulSoup


def describe_response(call, body, url):
    final = urlsplit(url)
    call.update(response_host=final.netloc, response_path=final.path)
    call['bytes_read'] = call.get('bytes_read', 0) + len(body)
    if not body:
        return
    decoded = body[:65536].decode('utf-8', errors='replace')
    if '\ufffd' in decoded:
        decoded = body[:65536].decode('euc-kr', errors='replace')
    title = re.search(r'<title[^>]*>(.*?)</title>', decoded, re.I | re.S)
    if title:
        call['response_title'] = unescape(re.sub(r'\s+', ' ', title.group(1)).strip())[:160]
    # Small HTML error/redirect pages only. Do not retain JSON calendars or normal pages.
    if len(body) < 3000 and decoded.lstrip('\ufeff \r\n\t').startswith('<'):
        call['response_notice'] = BeautifulSoup(decoded, 'html.parser').get_text(' ', strip=True)[:240]
        notice = re.search(r'''alert\s*\(\s*["']([^"']+)''', decoded)
        if notice:
            call['response_notice'] = notice.group(1)[:240]
    category = diagnose_source({'http_calls':[call], 'slots':1})['category']
    if category in {'hosting_expired','human_verification','access_restricted'}:
        call['source_problem'] = category


def diagnose_source(check):
    calls = [c for c in check.get('http_calls', []) if not c.get('recovered')]
    text = ' '.join(str(c.get(k, '')) for c in calls for k in ('response_title','response_notice','response_path')).lower()
    codes = {c.get('status') for c in calls}
    if 'serviceexpire' in text or 'expiration.html' in text or '호스팅 서비스 이용 기간이 만료' in text:
        return {'category':'hosting_expired', 'reason':'공식 사이트 호스팅 만료 안내 반환'}
    if any(x in text for x in ('prove that you are human', '자동등록방지', '보안절차', 'captcha')):
        return {'category':'human_verification', 'reason':'공식 사이트 사람 확인·보안절차 화면 반환'}
    if 403 in codes or any(x in text for x in ('접근이 제한', '접근 제한', '접근을 차단', 'access denied', 'access is restricted', '해외 ip', '해외ip')):
        return {'category':'access_restricted', 'reason':'공식 사이트 접근 제한 응답'}
    if 404 in codes:
        return {'category':'endpoint_missing', 'reason':'기존 공식 예약 경로 HTTP 404'}
    if any(c.get('error') in {'TimeoutError','ConnectTimeout','ReadTimeout'} for c in calls):
        return {'category':'source_timeout', 'reason':'공식 예약 응답 시간 초과'}
    if check.get('error'):
        return {'category':'source_validation', 'reason':'공식 날짜·지점·예약 응답 검증 실패'}
    if not check.get('slots'):
        return {'category':'empty_calendar', 'reason':'검증 가능한 공개 시간표 없음 — 미오픈·예약처 변경 확인 필요'}
    return {'category':'source_warning', 'reason':'일부 날짜 응답 또는 시간표 검증 경고'}
