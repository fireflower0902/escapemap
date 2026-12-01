"""공식 날짜·지점 입력값과 명시적 예약 문구를 검증하는 신규 HTML 예약처."""
import re,time
from datetime import date,datetime,timedelta
import requests
from bs4 import BeautifulSoup
from app.firestore_db import init_firestore,get_db,get_or_create_theme,upsert_cafe_date_schedules
SITES = [
 {'cafe_id':'official_solver_1','kind':'solver','branch':'S1','url':'http://solver-gd.com/sub/03_1.html'},
 {'cafe_id':'official_solver_2','kind':'solver','branch':'S2','url':'http://solver-gd.com/sub/03_1.html'},
 {'cafe_id':'official_thecode_chuncheon','kind':'code','url':'http://thecode03.kr/booking/booking.php'},
]

def parse_page(html,site,day):
    soup=BeautifulSoup(html,'html.parser')
    field='H_Date' if site['kind']=='solver' else 'reserv_day'
    selected=soup.select_one('input[name="'+field+'"]')
    if selected is None or selected.get('value')!=day: raise ValueError('공식 응답 날짜 불일치')
    if site['kind']=='solver':
        branch=soup.select_one('input[name="JIJEM"]')
        if branch is None or branch.get('value')!=site['branch']: raise ValueError('공식 응답 지점 불일치')
    rows=[]
    for block in soup.select('.reservTime' if site['kind']=='solver' else '.list-item'):
        title=block.select_one('h3' if site['kind']=='solver' else 'h4')
        if not title:continue
        name=''.join(str(x) for x in title.find_all(string=True,recursive=False)).strip() if site['kind']=='solver' else title.get_text(' ',strip=True)
        slots=[]
        for li in block.select('li'):
            text=li.get_text(' ',strip=True);m=re.search(r'\b([0-2]\d:[0-5]\d)\b',text)
            if not m:continue
            if any(t in text for t in ['예약불가','예약마감','예약완료']):status='full'
            elif '예약가능' in text:status='available'
            else:raise ValueError('미확인 예약 상태')
            # Keep the official selector URL rather than synthesizing a submit action.
            slots.append({'time':m[1],'status':status,'booking_url':site['url']+('?JIJEM='+site['branch']+'&H_Date='+day if site['kind']=='solver' else '') if status=='available' else None})
        if name and slots:rows.append({'name':name,'slots':slots})
    return rows

def main(days=6):
    init_firestore();db=get_db()
    for site in SITES:
        for offset in range(days+1):
            day=(date.today()+timedelta(days=offset)).isoformat()
            if site['kind']=='solver':
                response=requests.get(site['url'],params={'JIJEM':site['branch'],'H_Date':day},timeout=20);response.raise_for_status();html=response.content.decode('euc-kr')
            else:
                response=requests.post(site['url'],data={'reserv_day':day,'theme_idx':''},timeout=20);response.raise_for_status();html=response.content.decode('utf-8')
            rows=parse_page(html,site,day);themes={}
            for row in rows:
                tid=get_or_create_theme(db,site['cafe_id'],row['name'],{'is_active':True})
                themes[tid]={'slots':row['slots']}
            if themes:upsert_cafe_date_schedules(db,day,site['cafe_id'],themes,datetime.now().isoformat())
            time.sleep(.5)
if __name__=='__main__':main()
