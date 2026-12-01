"""
이스케이프탑 + 에베레스트이스케이프 테마 + 스케줄 DB 동기화 스크립트.

사이트: 각 지점별 독립 사이트 (kwangjutop.com, busantop.net 등)
예약 시스템: 네이버 예약 (booking.naver.com) GraphQL API

이스케이프탑 지점:
  광주점  businessId=19971   cafe_id=1856406910  area=gwangju
  부산점  businessId=19907   cafe_id=665041653   area=busan
  창원점  businessId=70013   cafe_id=1097124167  area=gyeongnam
  울산점  businessId=25732   cafe_id=284779798   area=ulsan
  수원점  businessId=85882   cafe_id=836762242   area=gyeonggi
  대전점  businessId=44773   cafe_id=1973717836  area=daejeon

기타 네이버예약 지점:
  에베레스트이스케이프            businessId=900300   bizTypeId=6  cafe_id=164116124  area=gyeonggi
  브레이크아웃이스케이프 해운대본점  businessId=27519    cafe_id=170158027  area=busan
  브레이크아웃이스케이프 홍대점     businessId=110544   cafe_id=451924760  area=hongdae
  나비잠 방탈출 1호점             businessId=1564927  cafe_id=713424921  area=gyeonggi
  나비잠방탈출 2호점              businessId=1583178  cafe_id=704757588  area=gyeonggi
  리얼월드 커넥트현대 청주점       businessId=1438216  cafe_id=1488706210 area=chungbuk
  오늘탈출 고양점                 businessId=284482   cafe_id=300855776  area=gyeonggi
  시그널헌터 광교중앙점            businessId=1556188  cafe_id=215947527  area=gyeonggi
  타임이스케이프 창원점            businessId=1325475  cafe_id=27607543   area=gyeongnam
  브레인이스케이프 광주점          businessId=427883   cafe_id=1459848720 area=gwangju
  방탈출추리존 대전              businessId=509345   cafe_id=2138163704 area=daejeon
  러시아워방탈출 3호점 광주        businessId=1370021  cafe_id=2102768222 area=gwangju
  러시아워방탈출 로드맨션 광주      businessId=540364   cafe_id=942247508  area=gwangju
  카타르시스이스케이프 서면 부산     businessId=737799   cafe_id=1358303820 area=busan
  판타지아방탈출카페 광주           businessId=795803   cafe_id=100018735  area=gwangju
API:
  POST https://booking.naver.com/graphql
  - bizItems 쿼리: 지점별 테마 목록 반환
  - schedule 쿼리: bizItemId + 날짜 범위 → daily summary 또는 hourly 슬롯

스케줄 응답:
  hourly: [{
    unitStartTime: "YYYY-MM-DD HH:MM:SS",  (KST)
    unitBookingCount: int,  (예약된 수)
    unitStock: int,         (총 슬롯 수)
  }]
  → unitBookingCount < unitStock → available

예약 URL: https://booking.naver.com/booking/12/bizes/{businessId}/items/{bizItemId}

실행:
  cd escape-aggregator/backend
  uv run python scripts/sync_escapetop_db.py
  uv run python scripts/sync_escapetop_db.py --no-schedule
  uv run python scripts/sync_escapetop_db.py --days 14
"""

import json
import re
import ssl
import sys
import time
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

BACKEND_DIR = Path(__file__).parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app.config import settings
from app.firestore_db import (
    init_firestore, get_db, upsert_cafe,
    get_or_create_theme, upsert_cafe_date_schedules,
    load_cafe_hashes, save_cafe_hashes,
)

NAVER_BOOKING_URL = "https://booking.naver.com"
GRAPHQL_URL = NAVER_BOOKING_URL + "/graphql"
BUSINESS_TYPE_ID = 12
REQUEST_DELAY = 0.5

BRANCHES = [
    # 공식 매장 예약 탭의 독립 네이버 예약처. 당일 미지원·4테마 범위.
    {'cafe_id': '27413260', 'business_id': '20104', 'business_type_id': 12, 'name': '큐브이스케이프', 'branch_name': '홍대점', 'address': '서울 마포구 양화로16길 15 무광빌딩 4층', 'area': 'hongdae', 'site_url': 'https://booking.naver.com/booking/12/bizes/20104', 'theme_names': {'3244143': '피라미드', '223821': 'Monkey House', '223822': '장기밀매', '224516': '헨젤과 그레텔'}},
    # 공식 네이버 예약 전환 안내 및 동일 주소의 매장 예약 탭 확인.
    {'cafe_id': '911063716', 'business_id': '1475391', 'business_type_id': 12, 'name': '더트랩', 'branch_name': '수유점', 'address': '서울 강북구 도봉로 363 구봉빌딩 4층', 'area': 'seoul_other', 'site_url': 'https://booking.naver.com/booking/12/bizes/1475391'},
    # 실제 매장 예약 탭 및 네이버 공식 사업장 주소 확인.
    {'cafe_id': '1252080396', 'business_id': '729652', 'business_type_id': 6, 'name': '할리갈리인더룸방탈출시즌2', 'branch_name': None, 'address': '경기 고양시 일산동구 무궁화로 20-11 라페스타 F동 3층 302호', 'area': 'gyeonggi', 'site_url': 'https://booking.naver.com/booking/6/bizes/729652'},
    # 네이버 공식 사업장 주소로 광안점 확인. 해운대27519와 구분.
    {'cafe_id': '1495650283', 'business_id': '1254695', 'business_type_id': 12, 'name': '브레이크아웃 광안', 'branch_name': None, 'address': '부산 수영구 남천바다로33번길 47 마린빌딩 2층', 'area': 'busan', 'site_url': 'https://booking.naver.com/booking/12/bizes/1254695'},
    # 공식 네이버 전환 공지와 동일 주소의 지점 예약 탭에서 확인.
    {'cafe_id': '2200000001', 'business_id': '1033386', 'business_type_id': 12, 'name': '셜록홈즈', 'branch_name': '부산기장정관점', 'address': '부산 기장군 정관읍 정관중앙로 45 1동 13층 1309·1310호', 'area': 'busan', 'site_url': 'https://booking.naver.com/booking/12/bizes/1033386'},
    {'cafe_id': '727312827', 'business_id': '1006824', 'business_type_id': 12,
     'name': '미스터리룸이스케이프', 'branch_name': '홍대2호점',
     'address': '서울 마포구 독막로7길 41 2층', 'area': 'hongdae',
     'site_url': 'https://booking.naver.com/booking/12/bizes/1006824'},
    # 룸즈에이 공식 공개 카탈로그가 명시한 독립 네이버 예약처.
    {'cafe_id': 'official_roomsa_41', 'business_id': '1180370', 'business_type_id': 12, 'name': '룸즈에이', 'branch_name': '강남점', 'address': '서울 강남구 역삼동 827-14, 지하 2층', 'area': 'gangnam', 'site_url': 'https://booking.naver.com/booking/12/bizes/1180370'},
    {'cafe_id': 'official_roomsa_42', 'business_id': '1180392', 'business_type_id': 12, 'name': '룸즈에이', 'branch_name': '대학로점', 'address': '서울 종로구 동숭동 1-65 해안빌딩, 지하 1층', 'area': 'myeongdong', 'site_url': 'https://booking.naver.com/booking/12/bizes/1180392'},
    {'cafe_id': 'official_roomsa_43', 'business_id': '1179265', 'business_type_id': 12, 'name': '룸즈에이', 'branch_name': '안양범계점', 'address': '경기 안양시 동안구 호계동 1041-2, 5층', 'area': 'gyeonggi', 'site_url': 'https://booking.naver.com/booking/12/bizes/1179265'},
    {'cafe_id': 'official_roomsa_44', 'business_id': '305335', 'business_type_id': 12, 'name': '룸즈에이', 'branch_name': '일산 웨스턴돔점', 'address': '경기 고양시 일산동구 장항동 847, 웅신아트프라자 312호', 'area': 'gyeonggi', 'site_url': 'https://booking.naver.com/booking/12/bizes/305335'},
    {'cafe_id': 'official_roomsa_46', 'business_id': '1179486', 'business_type_id': 12, 'name': '룸즈에이', 'branch_name': '의정부점', 'address': '경기 의정부시 의정부동 158-10, 4층', 'area': 'gyeonggi', 'site_url': 'https://booking.naver.com/booking/12/bizes/1179486'},
    {'cafe_id': 'official_roomsa_47', 'business_id': '617834', 'business_type_id': 12, 'name': '룸즈에이', 'branch_name': '수원역점', 'address': '경기 수원시 팔달구 매산로1가 30-1, 3층', 'area': 'gyeonggi', 'site_url': 'https://booking.naver.com/booking/12/bizes/617834'},
    {'cafe_id': 'official_roomsa_48', 'business_id': '706303', 'business_type_id': 12, 'name': '룸즈에이', 'branch_name': '수원역 2호점', 'address': '경기 수원시 팔달구 매산로1가 40-1, 3층', 'area': 'gyeonggi', 'site_url': 'https://booking.naver.com/booking/12/bizes/706303'},
    {'cafe_id': 'official_roomsa_49', 'business_id': '281163', 'business_type_id': 12, 'name': '룸즈에이', 'branch_name': '대전둔산점', 'address': '대전 서구 둔산동 1063, 태형빌딩 7층', 'area': 'daejeon', 'site_url': 'https://booking.naver.com/booking/12/bizes/281163'},
    {'cafe_id': 'official_roomsa_50', 'business_id': '162323', 'business_type_id': 12, 'name': '룸즈에이', 'branch_name': '대전은행점', 'address': '대전 중구 은행동 33-2, 4층', 'area': 'daejeon', 'site_url': 'https://booking.naver.com/booking/12/bizes/162323'},
    {'cafe_id': 'official_roomsa_51', 'business_id': '72622', 'business_type_id': 12, 'name': '룸즈에이', 'branch_name': '부산남포점', 'address': '부산 중구 창선동2가 46-1', 'area': 'busan', 'site_url': 'https://booking.naver.com/booking/12/bizes/72622'},
    {'cafe_id': 'official_roomsa_52', 'business_id': '1181643', 'business_type_id': 12, 'name': '룸즈에이', 'branch_name': '부산서면점', 'address': '부산 부산진구 부전동 198-1 3층', 'area': 'busan', 'site_url': 'https://booking.naver.com/booking/12/bizes/1181643'},
    {'cafe_id': 'official_roomsa_53', 'business_id': '1179407', 'business_type_id': 12, 'name': '룸즈에이', 'branch_name': '광주수완점', 'address': '광주 광산구 수완동 1096 잭슨스테이크 건물5층', 'area': 'gwangju', 'site_url': 'https://booking.naver.com/booking/12/bizes/1179407'},
    {'cafe_id': '1544141348', 'business_id': '1476693', 'business_type_id': 12, 'name': '룸즈에이', 'branch_name': '광주수완 2호점', 'address': '광주 광산구 장신로 76 5층', 'area': 'gwangju', 'site_url': 'https://booking.naver.com/booking/12/bizes/1476693'},
    {'cafe_id': 'official_roomsa_54', 'business_id': '1181453', 'business_type_id': 12, 'name': '룸즈에이', 'branch_name': '광주상무점', 'address': '광주 서구 상무번영로 37 나우빌딩 6층', 'area': 'gwangju', 'site_url': 'https://booking.naver.com/booking/12/bizes/1181453'},
    {'cafe_id': 'official_roomsa_55', 'business_id': '1179418', 'business_type_id': 12, 'name': '룸즈에이', 'branch_name': '대구동성로점', 'address': '대구 중구 공평동 34-2, 4층', 'area': 'daegu', 'site_url': 'https://booking.naver.com/booking/12/bizes/1179418'},
    {'cafe_id': 'official_roomsa_56', 'business_id': '1179432', 'business_type_id': 12, 'name': '룸즈에이', 'branch_name': '동성로2호점', 'address': '대구 중구 삼덕동1가 18-1, 4층', 'area': 'daegu', 'site_url': 'https://booking.naver.com/booking/12/bizes/1179432'},
    {'cafe_id': 'official_roomsa_57', 'business_id': '1179435', 'business_type_id': 12, 'name': '룸즈에이', 'branch_name': '동성로 아카데미점', 'address': '대구 중구 사일동 54-1, 3층', 'area': 'daegu', 'site_url': 'https://booking.naver.com/booking/12/bizes/1179435'},
    {'cafe_id': 'official_roomsa_83', 'business_id': '1682467', 'business_type_id': 12, 'name': '룸즈에이', 'branch_name': '대구스테이지점', 'address': '대구 중구 동성로2길 28 3층', 'area': 'daegu', 'site_url': 'https://booking.naver.com/booking/12/bizes/1682467'},
    {'cafe_id': 'official_roomsa_58', 'business_id': '1179429', 'business_type_id': 12, 'name': '룸즈에이', 'branch_name': '포항점', 'address': '경북 포항시 북구 상원동 462-5, 스타타워 5층', 'area': 'gyeongbuk', 'site_url': 'https://booking.naver.com/booking/12/bizes/1179429'},
    {'cafe_id': '802938757', 'business_id': '1180339', 'business_type_id': 12, 'name': '룸즈에이', 'branch_name': '부평점', 'address': '인천 부평구 부평동 199-24, 4층', 'area': 'incheon', 'site_url': 'https://booking.naver.com/booking/12/bizes/1180339'},
    {'cafe_id': 'official_roomsa_69', 'business_id': '1353367', 'business_type_id': 12, 'name': '룸즈에이', 'branch_name': '부평 2호점', 'address': '인천 부평구 부평문화로 75, 3층', 'area': 'incheon', 'site_url': 'https://booking.naver.com/booking/12/bizes/1353367'},

    {
        "cafe_id": "628138029",
        "business_id": "164665",
        "business_type_id": 12,
        "branch_name": "신림점",
        "name": "룸엘이스케이프",
        "address": "서울 관악구 신림로 322-4 2층",
        "area": "seoul_other",
        "site_url": "https://booking.naver.com/booking/12/bizes/164665",
    },
    {
        "cafe_id": "776644226",
        "business_id": "323856",
        "business_type_id": 12,
        "branch_name": None,
        "name": "하이드 방탈출",
        "address": "인천 남동구 논고개로123번길 35 칼리오페 515호",
        "area": "incheon",
        "site_url": "https://booking.naver.com/booking/12/bizes/323856",
    },
    {
        "cafe_id":          "1856406910",
        "business_id":      "19971",
        "business_type_id": 12,
        "branch_name":      "광주점",
        "name":             "이스케이프탑",
        "address":          "광주 동구 충장로3가 38-14",
        "area":             "gwangju",
        "site_url":         "http://kwangjutop.com",
    },
    {
        "cafe_id":          "665041653",
        "business_id":      "19907",
        "business_type_id": 12,
        "branch_name":      "부산점",
        "name":             "이스케이프탑",
        "address":          "부산 부산진구 부전동 520-14",
        "area":             "busan",
        "site_url":         "http://busantop.net",
    },
    {
        "cafe_id":          "1097124167",
        "business_id":      "70013",
        "business_type_id": 12,
        "branch_name":      "창원점",
        "name":             "이스케이프탑",
        "address":          "경남 창원시 성산구 상남동 13-4",
        "area":             "gyeongnam",
        "site_url":         "http://changwontop.net",
    },
    {
        "cafe_id":          "284779798",
        "business_id":      "25732",
        "business_type_id": 12,
        "branch_name":      "울산점",
        "name":             "이스케이프탑",
        "address":          "울산 남구 삼산동 1522-2",
        "area":             "ulsan",
        "site_url":         "http://www.ulsantop.net",
    },
    {
        "cafe_id":          "836762242",
        "business_id":      "85882",
        "business_type_id": 12,
        "branch_name":      "수원점",
        "name":             "이스케이프탑",
        "address":          "경기 수원시 팔달구 인계동 1032-8",
        "area":             "gyeonggi",
        "site_url":         "http://suwontop.net",
    },
    {
        "cafe_id":          "1973717836",
        "business_id":      "44773",
        "business_type_id": 12,
        "branch_name":      "대전점",
        "name":             "이스케이프탑",
        "address":          "대전 중구 은행동 166-2",
        "area":             "daejeon",
        "site_url":         "http://daejeontop.net",
    },
    # 에베레스트이스케이프 (경기 고양시 일산)
    {
        "cafe_id":          "164116124",
        "business_id":      "900300",
        "business_type_id": 6,
        "branch_name":      "",
        "name":             "에베레스트이스케이프",
        "address":          "경기 고양시 일산동구 백석동 1283-1",
        "area":             "gyeonggi",
        "site_url":         "http://everestescape.com",
    },
    # 괴담저장소 한강대 담력훈련 (서울 마포구)
    {
        "cafe_id":          "617331855",
        "business_id":      "1204854",
        "business_type_id": 12,
        "branch_name":      "한강대점",
        "name":             "괴담저장소",
        "address":          "서울 마포구 동교동 198-1",
        "area":             "hongdae",
        "site_url":         "https://mysteryzip.com",
        "normalize_theme":  True,  # "[월] 테마명" → "테마명" 정규화
    },
    # 괴담저장소 제일기숙학원 (별도 businessId)
    {
        "cafe_id":          "617331855",  # 같은 카카오 장소
        "business_id":      "1335513",
        "business_type_id": 12,
        "branch_name":      "한강대점",
        "name":             "괴담저장소",
        "address":          "서울 마포구 동교동 198-1",
        "area":             "hongdae",
        "site_url":         "https://mysteryzip.com",
        "normalize_theme":  True,
    },
    # 시크릿도어 방탈출카페 군포산본점 (bit.ly/3z5y45w → booking.naver.com/booking/12/bizes/731521)
    {
        "cafe_id":          "163640808",
        "business_id":      "731521",
        "business_type_id": 12,
        "branch_name":      "군포산본점",
        "name":             "시크릿도어",
        "address":          "경기 군포시 산본동 1136-2",
        "area":             "gyeonggi",
        "site_url":         "https://booking.naver.com/booking/12/bizes/731521",
    },
    # 브레이크아웃이스케이프 해운대본점 (busan.breakoutescapegame.com)
    {
        "cafe_id":          "170158027",
        "business_id":      "27519",
        "business_type_id": 12,
        "branch_name":      "해운대본점",
        "name":             "브레이크아웃이스케이프",
        "address":          "부산 해운대구 중동 1394-286",
        "area":             "busan",
        "site_url":         "https://busan.breakoutescapegame.com",
    },
    # 브레이크아웃이스케이프 홍대점 (hongdae.breakoutescapegame.com)
    {
        "cafe_id":          "451924760",
        "business_id":      "110544",
        "business_type_id": 12,
        "branch_name":      "홍대점",
        "name":             "브레이크아웃이스케이프",
        "address":          "서울 마포구 서교동 338-48",
        "area":             "hongdae",
        "site_url":         "https://hongdae.breakoutescapegame.com",
    },
    # 나비잠 방탈출 1호점 (nabijam.com - 네이버 예약)
    {
        "cafe_id":          "713424921",
        "business_id":      "1564927",
        "business_type_id": 12,
        "branch_name":      "1호점",
        "name":             "나비잠",
        "address":          "경기 안양시 동안구 호계동 1044-1",
        "area":             "gyeonggi",
        "site_url":         "https://nabijam.com",
    },
    # 나비잠방탈출 2호점 (nabijam.com - 네이버 예약)
    {
        "cafe_id":          "704757588",
        "business_id":      "1583178",
        "business_type_id": 12,
        "branch_name":      "2호점",
        "name":             "나비잠",
        "address":          "경기 안양시 동안구 호계동 1049",
        "area":             "gyeonggi",
        "site_url":         "https://nabijam.com",
    },
    # 리얼월드 커넥트현대 청주점 (cheongju.realworld.to - 네이버 예약)
    {
        "cafe_id":          "1488706210",
        "business_id":      "1438216",
        "business_type_id": 12,
        "branch_name":      "커넥트현대 청주점",
        "name":             "리얼월드",
        "address":          "충북 청주시",
        "area":             "chungbuk",
        "site_url":         "https://cheongju.realworld.to",
    },
    # 오늘탈출 고양점 (todayescape.com - 네이버 예약, 4시간 방탈출)
    {
        "cafe_id":          "300855776",
        "business_id":      "284482",
        "business_type_id": 12,
        "branch_name":      "고양점",
        "name":             "오늘탈출",
        "address":          "경기 고양시 일산동구 강송로74번길 8-18 지하1층",
        "area":             "gyeonggi",
        "site_url":         "https://www.todayescape.com",
    },
    # 시그널헌터 광교중앙점 (signalhunter.co.kr - 네이버 예약)
    {
        "cafe_id":          "215947527",
        "business_id":      "1556188",
        "business_type_id": 12,
        "branch_name":      "광교중앙점",
        "name":             "시그널헌터",
        "address":          "경기 수원시 영통구 이의동 1347-2",
        "area":             "gyeonggi",
        "site_url":         "https://www.signalhunter.co.kr",
    },
    # 타임이스케이프 창원점 (timeescape.co.kr - 네이버 예약)
    {
        "cafe_id":          "27607543",
        "business_id":      "1325475",
        "business_type_id": 12,
        "branch_name":      "창원점",
        "name":             "타임이스케이프",
        "address":          "경남 창원시 성산구 상남동 17-4",
        "area":             "gyeongnam",
        "site_url":         "http://www.timeescape.co.kr",
    },
    # 브레인이스케이프 광주점 (brain-escape.co.kr - 네이버 예약)
    {
        "cafe_id":          "1459848720",
        "business_id":      "427883",
        "business_type_id": 12,
        "branch_name":      "광주점",
        "name":             "브레인이스케이프",
        "address":          "광주 동구 황금동 20",
        "area":             "gwangju",
        "site_url":         "http://www.brain-escape.co.kr",
    },
    # 방탈출추리존 대전 (네이버 예약)
    {
        "cafe_id":          "2138163704",
        "business_id":      "509345",
        "business_type_id": 12,
        "branch_name":      "",
        "name":             "방탈출추리존",
        "address":          "대전 중구 은행동 168-5",
        "area":             "daejeon",
        "site_url":         "https://booking.naver.com/booking/12/bizes/509345",
    },
    # 러시아워방탈출카페 3호점 광주 (네이버 예약)
    {
        "cafe_id":          "2102768222",
        "business_id":      "1370021",
        "business_type_id": 12,
        "branch_name":      "3호점",
        "name":             "러시아워방탈출",
        "address":          "광주 동구 황금동 23-4",
        "area":             "gwangju",
        "site_url":         "https://booking.naver.com/booking/12/bizes/1370021",
    },
    # 러시아워방탈출카페 로드맨션 광주 (네이버 예약)
    {
        "cafe_id":          "942247508",
        "business_id":      "540364",
        "business_type_id": 12,
        "branch_name":      "로드맨션",
        "name":             "러시아워방탈출",
        "address":          "광주 북구 용봉동 159-13",
        "area":             "gwangju",
        "site_url":         "https://booking.naver.com/booking/12/bizes/540364",
    },
    # 카타르시스이스케이프 서면점 부산 (네이버 예약)
    {
        "cafe_id":          "1358303820",
        "business_id":      "737799",
        "business_type_id": 12,
        "branch_name":      "서면점",
        "name":             "카타르시스이스케이프",
        "address":          "부산 부산진구 부전동 187-10",
        "area":             "busan",
        "site_url":         "https://booking.naver.com/booking/12/bizes/737799",
    },
    # 판타지아방탈출카페 광주 (네이버 예약)
    {
        "cafe_id":          "100018735",
        "business_id":      "795803",
        "business_type_id": 12,
        "branch_name":      "",
        "name":             "판타지아방탈출카페",
        "address":          "광주 북구 용봉동 153-9",
        "area":             "gwangju",
        "site_url":         "https://booking.naver.com/booking/12/bizes/795803",
    },
    # 하이드앤시크 홍대점 / 위드방탈출카페 (withescaper.com)
    {
        "cafe_id":          "554838835",
        "business_id":      "594531",
        "business_type_id": 12,
        "branch_name":      "홍대점",
        "name":             "하이드앤시크",
        "address":          "서울 마포구 동교동 203-57",
        "area":             "hongdae",
        "site_url":         "http://withescaper.com",
        "normalize_theme":  True,  # "[N월 예약]" 제거
    },
    # 더락이스케이프 하단점 (부산 - 네이버 예약)
    {
        "cafe_id":          "1023995566",
        "business_id":      "762346",
        "business_type_id": 12,
        "branch_name":      "하단점",
        "name":             "더락이스케이프",
        "address":          "부산 사하구 하단동 511-4",
        "area":             "busan",
        "site_url":         "https://booking.naver.com/booking/12/bizes/762346",
    },
    # 더락이스케이프 경성대점 (부산 - 네이버 예약)
    {
        "cafe_id":          "1502372343",
        "business_id":      "263451",
        "business_type_id": 12,
        "branch_name":      "경성대점",
        "name":             "더락이스케이프",
        "address":          "부산 남구 대연동 58-35",
        "area":             "busan",
        "site_url":         "https://booking.naver.com/booking/12/bizes/263451",
    },
    # 더락이스케이프 부산대점 (부산 - 네이버 예약)
    {
        "cafe_id":          "1448469234",
        "business_id":      "237839",
        "business_type_id": 12,
        "branch_name":      "부산대점",
        "name":             "더락이스케이프",
        "address":          "부산 금정구 장전동 302-13",
        "area":             "busan",
        "site_url":         "https://booking.naver.com/booking/12/bizes/237839",
    },
    # 방탈출카페 숨바꼭질 3호점 광주 (네이버 예약)
    {
        "cafe_id":          "632336157",
        "business_id":      "634218",
        "business_type_id": 12,
        "branch_name":      "3호점",
        "name":             "숨바꼭질",
        "address":          "광주 동구 금남로 250-9",
        "area":             "gwangju",
        "site_url":         "https://booking.naver.com/booking/12/bizes/634218",
    },
    # 방탈출카페 숨바꼭질 2호점 광주 (네이버 예약)
    {
        "cafe_id":          "923379950",
        "business_id":      "416289",
        "business_type_id": 12,
        "branch_name":      "2호점",
        "name":             "숨바꼭질",
        "address":          "광주 북구 우치로100번길 27",
        "area":             "gwangju",
        "site_url":         "https://booking.naver.com/booking/12/bizes/416289",
    },
    # 루팡방탈출카페 청주 본점 (네이버 예약)
    {
        "cafe_id":          "2011481622",
        "business_id":      "765025",
        "business_type_id": 12,
        "branch_name":      "본점",
        "name":             "루팡방탈출카페",
        "address":          "충북 청주시 상당구 성안로 26-1",
        "area":             "chungbuk",
        "site_url":         "https://booking.naver.com/booking/12/bizes/765025",
    },
    # 루팡방탈출카페 청주 1호점 (네이버 예약)
    {
        "cafe_id":          "1574310774",
        "business_id":      "751404",
        "business_type_id": 12,
        "branch_name":      "1호점",
        "name":             "루팡방탈출카페",
        "address":          "충북 청주시 상당구 상당로91번길 29",
        "area":             "chungbuk",
        "site_url":         "https://booking.naver.com/booking/12/bizes/751404",
    },
    # 코드미스터리 부산 (네이버 예약)
    {
        "cafe_id":          "1865048385",
        "business_id":      "84222",
        "business_type_id": 12,
        "branch_name":      "",
        "name":             "코드미스터리",
        "address":          "부산 남구 용소로8번길 14 3층",
        "area":             "busan",
        "site_url":         "https://booking.naver.com/booking/12/bizes/84222",
    },
    # 수원방탈출연구소 (네이버 예약)
    {
        "cafe_id":          "1458988059",
        "business_id":      "1379992",
        "business_type_id": 12,
        "branch_name":      "",
        "name":             "수원방탈출연구소",
        "address":          "경기 수원시 팔달구 인계로124번길 41-13",
        "area":             "gyeonggi",
        "site_url":         "https://booking.naver.com/booking/12/bizes/1379992",
    },
    # 하일이스케이프 목포 (네이버 예약)
    {
        "cafe_id":          "1124781432",
        "business_id":      "20197",
        "business_type_id": 12,
        "branch_name":      "",
        "name":             "하일이스케이프",
        "address":          "전남 목포시 비파로43번길 40",
        "area":             "jeonnam",
        "site_url":         "https://booking.naver.com/booking/12/bizes/20197",
    },
    # 더리얼방탈출카페 순천점 (네이버 예약)
    {
        "cafe_id":          "902256384",
        "business_id":      "638554",
        "business_type_id": 12,
        "branch_name":      "순천점",
        "name":             "더리얼방탈출카페",
        "address":          "전남 순천시 중앙6길 3-1",
        "area":             "jeonnam",
        "site_url":         "https://booking.naver.com/booking/12/bizes/638554",
    },
    # 원타임방탈출카페 전주신시가지점 (네이버 예약)
    {
        "cafe_id":          "625095198",
        "business_id":      "1205871",
        "business_type_id": 12,
        "branch_name":      "전주신시가지점",
        "name":             "원타임방탈출카페",
        "address":          "전북 전주시 완산구 홍산중앙로 41",
        "area":             "jeonbuk",
        "site_url":         "https://booking.naver.com/booking/12/bizes/1205871",
    },
    # 어디든가게 경주 (네이버 예약)
    {
        "cafe_id":          "570199530",
        "business_id":      "303872",
        "business_type_id": 12,
        "branch_name":      "",
        "name":             "어디든가게",
        "address":          "경북 경주시 동문로 38",
        "area":             "gyeongbuk",
        "site_url":         "https://booking.naver.com/booking/12/bizes/303872",
    },
    # 구미랑방탈출카페 (네이버 예약)
    {
        "cafe_id":          "202030183",
        "business_id":      "491000",
        "business_type_id": 12,
        "branch_name":      "",
        "name":             "구미랑방탈출카페",
        "address":          "경북 구미시 인동32길 22-12",
        "area":             "gyeongbuk",
        "site_url":         "https://booking.naver.com/booking/12/bizes/491000",
    },
    # 더와이방탈출카페 포항 (네이버 예약)
    {
        "cafe_id":          "332798783",
        "business_id":      "1316365",
        "business_type_id": 12,
        "branch_name":      "",
        "name":             "더와이방탈출카페",
        "address":          "경북 포항시 북구 중앙상가4길 15",
        "area":             "gyeongbuk",
        "site_url":         "https://booking.naver.com/booking/12/bizes/1316365",
    },
    # 트랩코리아 삼산점 울산 (네이버 예약)
    {
        "cafe_id":          "27575809",
        "business_id":      "72634",
        "business_type_id": 12,
        "branch_name":      "삼산점",
        "name":             "트랩코리아",
        "address":          "울산 남구 삼산중로74번길 6",
        "area":             "ulsan",
        "site_url":         "https://booking.naver.com/booking/12/bizes/72634",
    },
    # 더챕터 홍대점 (네이버 예약)
    {
        "cafe_id":          "1611418578",
        "business_id":      "1473904",
        "business_type_id": 12,
        "branch_name":      "홍대점",
        "name":             "더챕터",
        "address":          "서울 마포구 와우산로 79 5층",
        "area":             "hongdae",
        "site_url":         "https://booking.naver.com/booking/12/bizes/1473904",
    },
    # 필더블랭크 (네이버 예약)
    {
        "cafe_id":          "1719351380",
        "business_id":      "1548412",
        "business_type_id": 12,
        "branch_name":      "",
        "name":             "필더블랭크",
        "address":          "서울 마포구 동교동 201-6",
        "area":             "hongdae",
        "site_url":         "https://booking.naver.com/booking/12/bizes/1548412",
    },
    # 하이드앤시크 쌈지길점 (fuzzyline.co.kr - 네이버 예약)
    {
        "cafe_id":          "1944665207",
        "business_id":      "792647",
        "business_type_id": 12,
        "branch_name":      "쌈지길점",
        "name":             "하이드앤시크",
        "address":          "서울 종로구 관훈동 38",
        "area":             "daehakro",
        "site_url":         "https://fuzzyline.co.kr",
    },
    # 에피소드방탈출 강남점 (epsd.co.kr - 네이버 예약)
    {
        "cafe_id":          "1277196871",
        "business_id":      "704325",
        "business_type_id": 12,
        "branch_name":      "강남점",
        "name":             "에피소드방탈출",
        "address":          "서울 강남구 강남대로98길 8",
        "area":             "gangnam",
        "site_url":         "https://www.epsd.co.kr",
    },
    # 에피소드방탈출 분당점 (네이버 예약)
    {
        "cafe_id":          "1411698841",
        "business_id":      "280688",
        "business_type_id": 12,
        "branch_name":      "분당점",
        "name":             "에피소드방탈출",
        "address":          "경기 성남시 분당구 황새울로360번길 12",
        "area":             "gyeonggi",
        "site_url":         "https://booking.naver.com/booking/12/bizes/280688",
    },
    # 겟어웨이방탈출카페 강남 (getawayesc.com - 네이버 예약)
    {
        "cafe_id":          "1871864524",
        "business_id":      "1073090",
        "business_type_id": 12,
        "branch_name":      "",
        "name":             "겟어웨이방탈출카페",
        "address":          "서울 강남구 역삼동 830-38",
        "area":             "gangnam",
        "site_url":         "https://getawayesc.com",
    },
    # 인스테이지 방탈출 춘천 (네이버 예약)
    {
        "cafe_id":          "1415278100",
        "business_id":      "891433",
        "business_type_id": 12,
        "branch_name":      "",
        "name":             "인스테이지방탈출",
        "address":          "강원 춘천시 서부대성로 196 3층",
        "area":             "gangwon",
        "site_url":         "https://booking.naver.com/booking/12/bizes/891433",
    },
    # 더패닉방탈출카페 포항 (네이버 예약, bizTypeId=10)
    {
        "cafe_id":          "1266197087",
        "business_id":      "52738",
        "business_type_id": 10,
        "branch_name":      "",
        "name":             "더패닉방탈출카페",
        "address":          "경북 포항시 북구 대흥동 605-2",
        "area":             "gyeongbuk",
        "site_url":         "https://booking.naver.com/booking/10/bizes/52738",
    },
    # 체셔캣방탈출카페 용인 (네이버 예약)
    {
        "cafe_id":          "1831030495",
        "business_id":      "601362",
        "business_type_id": 12,
        "branch_name":      "",
        "name":             "체셔캣방탈출카페",
        "address":          "경기 용인시 기흥구 죽전로 15 3층 302호",
        "area":             "gyeonggi",
        "site_url":         "https://booking.naver.com/booking/12/bizes/601362",
    },
    # 씨이스케이프 성남 (네이버 예약)
    {
        "cafe_id":          "657876723",
        "business_id":      "727743",
        "business_type_id": 12,
        "branch_name":      "",
        "name":             "씨이스케이프",
        "address":          "경기 성남시 중원구 제일로35번길 56 3층",
        "area":             "gyeonggi",
        "site_url":         "https://booking.naver.com/booking/12/bizes/727743",
    },
    # 월투월방탈출 관악 (네이버 예약)
    {
        "cafe_id":          "763904207",
        "business_id":      "570203",
        "business_type_id": 12,
        "branch_name":      "",
        "name":             "월투월방탈출",
        "address":          "서울 관악구 남부순환로226길 9 지하 1층",
        "area":             "sinlim",
        "site_url":         "https://booking.naver.com/booking/12/bizes/570203",
    },
    # 미스터리담 일산 (네이버 예약)
    {
        "cafe_id":          "1436082735",
        "business_id":      "1575275",
        "business_type_id": 12,
        "branch_name":      "",
        "name":             "미스터리담",
        "address":          "경기 고양시 일산동구 강송로73번길 34 1층",
        "area":             "gyeonggi",
        "site_url":         "https://booking.naver.com/booking/12/bizes/1575275",
    },
    # 찰리이스케이프 잠실 (네이버 예약)
    {
        "cafe_id":          "1682203426",
        "business_id":      "1105850",
        "business_type_id": 12,
        "branch_name":      "",
        "name":             "찰리이스케이프",
        "address":          "서울 송파구 백제고분로7길 52-5 지하 1층",
        "area":             "jamsil",
        "site_url":         "https://booking.naver.com/booking/12/bizes/1105850",
    },
    # 이스케이프월드 수원 (네이버 예약)
    {
        "cafe_id":          "901719185",
        "business_id":      "1413691",
        "business_type_id": 12,
        "branch_name":      "",
        "name":             "이스케이프월드",
        "address":          "경기 수원시 팔달구 인계로 140",
        "area":             "gyeonggi",
        "site_url":         "https://booking.naver.com/booking/12/bizes/1413691",
    },
    # 2026-11-16: 공식 네이버 예약 화면의 상호·주소 확인한 추가 지점
    {"cafe_id": "1501825629", "business_id": "608353", "business_type_id": 12, "branch_name": "", "name": "강릉방탈출카페", "address": "강원특별자치도 강릉시 경강로 2106", "area": "gangwon", "site_url": "https://booking.naver.com/booking/12/bizes/608353"},
    {"cafe_id": "786094598", "business_id": "414814", "business_type_id": 12, "branch_name": "", "name": "광주방탈출카페 식스센스", "address": "광주 북구 우치로90번길 5", "area": "gwangju", "site_url": "https://booking.naver.com/booking/12/bizes/414814"},
    {"cafe_id": "964420524", "business_id": "302519", "business_type_id": 12, "branch_name": "청주직영점", "name": "다락방방탈출카페", "address": "충북 청주시 상당구 성안로 3", "area": "chungbuk", "site_url": "https://booking.naver.com/booking/12/bizes/302519"},
    {"cafe_id": "1900192470", "business_id": "1132507", "business_type_id": 12, "branch_name": "", "name": "도파민방탈출", "address": "경기 안산시 단원구 고잔로 108", "area": "gyeonggi", "site_url": "https://booking.naver.com/booking/12/bizes/1132507"},
    {"cafe_id": "716654663", "business_id": "435574", "business_type_id": 12, "branch_name": "", "name": "두잇이스케이프", "address": "경기 구리시 검배로6번길 23", "area": "gyeonggi", "site_url": "https://booking.naver.com/booking/12/bizes/435574"},
    {"cafe_id": "40766168", "business_id": "843881", "business_type_id": 12, "branch_name": "", "name": "드림이스케이프", "address": "서울 광진구 아차산로 238", "area": "konkuk", "site_url": "https://booking.naver.com/booking/12/bizes/843881"},
    {"cafe_id": "1560724472", "business_id": "600145", "business_type_id": 12, "branch_name": "", "name": "방탈출 미로", "address": "서울 은평구 연서로29길 16", "area": "seoul_other", "site_url": "https://booking.naver.com/booking/12/bizes/600145"},
    {"cafe_id": "1992606174", "business_id": "699944", "business_type_id": 12, "branch_name": "", "name": "방탈출고", "address": "인천 부평구 충선로203번길 16", "area": "incheon", "site_url": "https://booking.naver.com/booking/12/bizes/699944"},
    {"cafe_id": "401872428", "business_id": "1364198", "business_type_id": 12, "branch_name": "가로수길점", "name": "시그널헌터", "address": "서울 강남구 강남대로152길 40", "area": "gangnam", "site_url": "https://booking.naver.com/booking/12/bizes/1364198"},
    {"cafe_id": "1945917235", "business_id": "1497247", "business_type_id": 12, "branch_name": "동탄점", "name": "시그널헌터", "address": "경기 화성시 동탄구 동탄중심상가2길 7", "area": "gyeonggi", "site_url": "https://booking.naver.com/booking/12/bizes/1497247"},
    {"cafe_id": "1019017181", "business_id": "959761", "business_type_id": 6, "branch_name": "", "name": "신나는방탈출", "address": "부산 중구 남포길 5", "area": "busan", "site_url": "https://booking.naver.com/booking/6/bizes/959761"},
    {"cafe_id": "1741880444", "business_id": "600816", "business_type_id": 12, "branch_name": "", "name": "코드나인방탈출카페", "address": "충남 당진시 당진중앙2로 85-6", "area": "chungnam", "site_url": "https://booking.naver.com/booking/12/bizes/600816"},
    {"cafe_id": "422613765", "business_id": "1481465", "business_type_id": 12, "branch_name": "", "name": "파노라마 부산", "address": "부산 남구 용소로14번길 9", "area": "busan", "site_url": "https://booking.naver.com/booking/12/bizes/1481465"},
    {"cafe_id": "746135486", "business_id": "1061698", "business_type_id": 12, "branch_name": "건대점", "name": "플레이더월드", "address": "서울 광진구 동일로20길 98", "area": "konkuk", "site_url": "https://booking.naver.com/booking/12/bizes/1061698"},
    {'cafe_id': '841734382', 'business_id': '999864', 'business_type_id': 12, 'branch_name': '강남점', 'name': '플레이더월드', 'address': '서울 서초구 사평대로56길 14', 'area': 'gangnam', 'site_url': 'https://booking.naver.com/booking/12/bizes/999864'},
    {'cafe_id': '1224388097', 'business_id': '1323458', 'business_type_id': 12, 'branch_name': '대전은행점', 'name': '플레이더월드', 'address': '대전 중구 대종로480번길 7', 'area': 'daejeon', 'site_url': 'https://booking.naver.com/booking/12/bizes/1323458'},
{'cafe_id': 'official_sforest', 'business_id': '358969', 'business_type_id': 12, 'name': '비밀의숲', 'branch_name': '홍대점', 'address': '서울특별시 마포구 잔다리로6길 30 3층', 'area': 'hongdae', 'site_url': 'https://booking.naver.com/booking/12/bizes/358969', 'theme_names': {'3973374': 'ABYSS', '3791587': 'OVERKILL', '4976415': 'DREAM RAIL', '4976450': 'BESTSELLER', '4103946': 'REPLAY'}},
]

_SSL_CTX = ssl.create_default_context()
_SSL_CTX.check_hostname = False
_SSL_CTX.verify_mode = ssl.CERT_NONE

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
    "Content-Type": "application/json",
    "Origin": NAVER_BOOKING_URL,
    "Referer": NAVER_BOOKING_URL + "/",
    "Accept": "application/json",
}

# 이름에 이 문자열이 포함된 아이템은 중복(이벤트전용 등) 처리 → 스킵
_SKIP_KEYWORDS = ["오전이벤트", "이벤트전용", "이벤트 전용", "오전할인", "이벤트"]


def _normalize_theme_name(name: str) -> str:
    """
    월별 bizItem 접두/접미 제거.
    - "[N월] 테마명" → "테마명"
    - "테마명 [N월 예약]" → "테마명"
    - "테마명 [N월]" → "테마명"
    """
    # 앞쪽 "[N월] " 패턴 제거
    name = re.sub(r"^\[\d+월\]\s*", "", name)
    # 뒤쪽 " [N월...]" 패턴 제거
    name = re.sub(r"\s*\[\d+월[^\]]*\]\s*$", "", name)
    return name.strip()


def _graphql(query: str, variables: dict) -> dict:
    payload = json.dumps({"query": query, "variables": variables}).encode()
    req = urllib.request.Request(GRAPHQL_URL, data=payload, headers=HEADERS)
    try:
        with urllib.request.urlopen(req, timeout=15, context=_SSL_CTX) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception as e:
        print(f"  [WARN] GraphQL 요청 실패: {e}")
        return {}


def _fetch_biz_items(business_id: str) -> list[dict]:
    """지점의 모든 테마(bizItem) 목록 반환."""
    q = """
    query bizItems($bizItemsParams: BizItemsParams) {
      bizItems(input: $bizItemsParams) {
        businessId bizItemId name
      }
    }
    """
    data = _graphql(q, {"bizItemsParams": {"businessId": business_id}})
    return data.get("data", {}).get("bizItems", [])


def _fetch_hourly_slots(business_id: str, biz_item_id: str, target_date: date, business_type_id: int = 12) -> list[dict]:
    """특정 날짜의 시간별 슬롯 반환."""
    date_str = target_date.strftime("%Y-%m-%dT00:00:00")
    q = """
    query schedule($scheduleParams: ScheduleParams) {
      schedule(input: $scheduleParams) {
        bizItemSchedule {
          hourly {
            unitStartTime
            unitBookingCount
            unitStock
          }
        }
      }
    }
    """
    data = _graphql(q, {
        "scheduleParams": {
            "businessId": business_id,
            "bizItemId": biz_item_id,
            "businessTypeId": business_type_id,
            "startDateTime": date_str,
            "endDateTime": date_str,
        }
    })
    return (
        data.get("data", {})
        .get("schedule", {})
        .get("bizItemSchedule", {})
        .get("hourly", []) or []
    )


# ── DB 동기화 ──────────────────────────────────────────────────────────────────

def sync_one_branch(branch: dict, days: int) -> int:
    db = get_db()
    cafe_id = branch["cafe_id"]
    business_id = branch["business_id"]
    branch_name = branch["branch_name"]
    do_normalize = branch.get("normalize_theme", False)

    # 카페 meta upsert
    upsert_cafe(db, cafe_id, {
        "name":        branch["name"],
        "branch_name": branch_name,
        "address":     branch["address"],
        "area":        branch["area"],
        "website_url": branch["site_url"],
        "engine":      "naver_booking",
        "crawled":     True,
        "is_active":   True,
    })
    print(f"  [UPSERT] 카페: {branch['name']} {branch_name} (id={cafe_id})")

    # 테마 목록 가져오기
    biz_items = _fetch_biz_items(business_id)
    time.sleep(REQUEST_DELAY)

    # 이벤트전용 아이템 필터링
    regular_items = [
        item for item in biz_items
        if not any(kw in item.get("name", "") for kw in _SKIP_KEYWORDS)
    ]
    print(f"  테마: {len(regular_items)}개 (전체 {len(biz_items)}개 중 이벤트전용 제외)")

    if not regular_items:
        print(f"  [{branch_name}] 테마 없음, 건너뜀.")
        return 0

    # 테마 upsert & theme_doc_id 맵
    biz_item_to_doc: dict[str, str] = {}
    for item in regular_items:
        biz_item_id = item["bizItemId"]
        raw_name = item["name"].strip()
        theme_name = branch.get("theme_names", {}).get(str(biz_item_id), _normalize_theme_name(raw_name) if do_normalize else raw_name)
        doc_id = get_or_create_theme(db, cafe_id, theme_name, {
            "poster_url": None,
            "is_active":  True,
        })
        biz_item_to_doc[biz_item_id] = doc_id
        print(f"  [UPSERT] 테마: {theme_name}")

    # 스케줄 수집
    today = date.today()
    crawled_at = datetime.now()
    date_themes: dict[str, dict] = {}
    booking_base = f"{NAVER_BOOKING_URL}/booking/{branch.get("business_type_id", 12)}/bizes/{business_id}"

    for i in range(days + 1):
        target_date = today + timedelta(days=i)
        date_str = target_date.strftime("%Y-%m-%d")
        avail = full = 0

        for item in regular_items:
            biz_item_id = item["bizItemId"]
            doc_id = biz_item_to_doc[biz_item_id]
            booking_url = f"{booking_base}/items/{biz_item_id}"

            slots = _fetch_hourly_slots(business_id, biz_item_id, target_date, branch.get("business_type_id", 12))
            time.sleep(REQUEST_DELAY)

            for slot in slots:
                # unitStartTime: "YYYY-MM-DD HH:MM:SS" (KST)
                unit_time = slot.get("unitStartTime", "")
                if not unit_time or len(unit_time) < 16:
                    continue
                try:
                    time_part = unit_time[11:16]  # "HH:MM"
                    hh, mm = int(time_part[:2]), int(time_part[3:5])
                except Exception:
                    continue

                slot_dt = datetime(
                    target_date.year, target_date.month, target_date.day, hh, mm
                )
                if slot_dt <= datetime.now():
                    continue

                count = slot.get("unitBookingCount", 0)
                stock = slot.get("unitStock", 1)
                is_available = count < stock
                status = "available" if is_available else "full"

                date_themes.setdefault(date_str, {}).setdefault(
                    doc_id, {"slots": []}
                )["slots"].append({
                    "time":        f"{hh:02d}:{mm:02d}",
                    "status":      status,
                    "booking_url": booking_url if is_available else None,
                })
                if is_available:
                    avail += 1
                else:
                    full += 1

        print(f"  {date_str}: 가능 {avail} / 마감 {full}")

    # Firestore upsert
    known_hashes = load_cafe_hashes(db, cafe_id)
    new_hashes: dict[str, str] = {}
    writes = 0

    for date_str, themes in sorted(date_themes.items()):
        h = upsert_cafe_date_schedules(
            db, date_str, cafe_id, themes, crawled_at,
            known_hash=known_hashes.get(date_str),
        )
        if h:
            new_hashes[date_str] = h
            writes += 1

    if new_hashes:
        today_str = today.isoformat()
        save_cafe_hashes(db, cafe_id, {
            k: v for k, v in {**known_hashes, **new_hashes}.items()
            if k >= today_str
        })

    print(f"  스케줄 동기화: {writes}개 날짜 작성")
    return writes


# ── 메인 ──────────────────────────────────────────────────────────────────────

def main(run_schedule: bool = True, days: int = 14, start: int = 0, end: int | None = None) -> None:
    branches = BRANCHES[start:end]
    total = len(BRANCHES)
    end_idx = end if end is not None else total
    print("=" * 60)
    print(f"이스케이프탑 → DB 동기화 (인덱스 {start}~{end_idx - 1} / 전체 {total}개)")
    print("=" * 60)

    init_firestore(settings.firebase_credentials_path)

    for branch in branches:
        print(f"\n[ {branch['branch_name']} ] 동기화")
        try:
            sync_one_branch(branch, days=days if run_schedule else 0)
        except Exception as e:
            print(f"  [ERROR] {branch['branch_name']} 실패: {e}")

    print("\n" + "=" * 60)
    print("동기화 완료!")
    print("=" * 60)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="이스케이프탑 DB 동기화")
    parser.add_argument("--no-schedule", action="store_true", help="스케줄 동기화 건너뜀")
    parser.add_argument("--days", type=int, default=14, help="오늘부터 며칠치 수집 (기본 14)")
    parser.add_argument("--start", type=int, default=0, help="BRANCHES 시작 인덱스 (포함, 기본 0)")
    parser.add_argument("--end", type=int, default=None, help="BRANCHES 종료 인덱스 (미포함, 기본 전체)")
    args = parser.parse_args()
    main(run_schedule=not args.no_schedule, days=args.days, start=args.start, end=args.end)
