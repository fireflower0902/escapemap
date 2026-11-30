"""Mysterytown's public rev.main calendar; require exact branch and service date."""
import re
from types import SimpleNamespace
from urllib.parse import urljoin, urlsplit, parse_qs
from bs4 import BeautifulSoup


def parse_calendar(html, site, day, calendar_url):
    soup = BeautifulSoup(html, 'html.parser')
    for field, expected in [('rev_days', day.isoformat()), ('s_zizum', str(site['s_zizum']))]:
        node = soup.select_one(f'input[name="{field}"]')
        if node is None or node.get('value') != expected:
            raise ValueError('미스테리타운 요청 날짜/지점 불일치')
    branch = soup.select_one('.loca_sel')
    if branch is None or branch.get_text(strip=True) != site['calendar_branch_name']:
        raise ValueError('미스테리타운 지점명 불일치')
    result = []
    for box in soup.select('.thm_box > .box'):
        heading = box.select_one('.thm_tit')
        if heading is None or not heading.get_text(strip=True):
            raise ValueError('미스테리타운 테마명 누락')
        slots = []
        seen = set()
        for li in box.select('.time_list > li'):
            anchor = li.select_one('a')
            value = anchor.get_text(strip=True) if anchor else ''
            if not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d', value) or value in seen:
                raise ValueError('미스테리타운 시간표 변경 또는 중복')
            seen.add(value)
            link = anchor.get('href', '')
            if 'dead' in li.get('class', []) and not link:
                status, booking_url = 'full', None
            elif 'dead' not in li.get('class', []) and link:
                booking_url = urljoin(calendar_url, link)
                parsed = urlsplit(booking_url)
                query = parse_qs(parsed.query)
                if parsed.scheme != 'https' or parsed.netloc != urlsplit(calendar_url).netloc or parsed.path != urlsplit(calendar_url).path or query.get('go') != ['rev.make'] or not query.get('crypt_data'):
                    raise ValueError('미스테리타운 예약 링크 불일치')
                status = 'available'
            else:
                raise ValueError('미스테리타운 예약 상태 불명확')
            hh, mm = map(int, value.split(':'))
            slots.append({'time': SimpleNamespace(hour=hh, minute=mm), 'status': status, 'booking_url': booking_url})
        image = box.select_one('img[src]')
        result.append({'theme_name': heading.get_text(strip=True), 'poster_url': urljoin(calendar_url, image['src']) if image else None, 'slots': slots})
    if not result:
        raise ValueError('미스테리타운 공개 시간표 없음')
    return result
