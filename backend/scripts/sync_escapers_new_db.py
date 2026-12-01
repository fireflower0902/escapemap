"""공식 지점별 도메인을 유지하는 이스케이퍼스 신규 예약처."""
from unittest.mock import patch
from scripts import sync_escapers_db as base
BRANCHES = [
 {'cafe_id':'official_escapers_9','branch_name':'대구동성로점','group_pk':9,'group_phone':'053-710-5222','area':'daegu','address':'대구광역시 중구 동성로6길 22 4층','base_url':'https://escapersd.com'},
 {'cafe_id':'official_escapers_2','branch_name':'홍대2호점','group_pk':2,'group_phone':'010-6672-5216','area':'hongdae','address':'서울특별시 마포구 와우산로17길 19-24 지하1층','base_url':'http://www.escapers.co.kr'},
]
CATALOG_NAMES = {
 9: {'끝까지 간다':'Catch Me If You Can','돈싱크':"Don't think",'멍스타그램':'Mungstagram','서커스 : 동성극단의 사정':'CIRCUS','웰컴 투 캔디샵':'Welcome to CANDYSHOP','폰부스':'Phone booth'},
 2: {'네모네모 마믈메는 무슨밀미 밋멋믈까?':'What happened to the village of Nemo Nemo?','만약, 당신이 길을 잃었다면':"If you're lost",'멍스타그램':'Mungstagram','인생낚시':'Fisherman'},
}
def canonical_response(data, group_pk):
    # Public theme pages identify the active catalog; the API also exposes hidden rows.
    result=dict(data); themes=[]; allowed=set()
    for row in data.get('data',[]):
        title=CATALOG_NAMES[group_pk].get(row.get('title','').strip())
        if title:
            themes.append(dict(row,title=title));allowed.add(str(row['PK']))
    result['data']=themes
    result['times']={k:v for k,v in data.get('times',{}).items() if str(k) in allowed}
    return result

def main(days=6):
    for branch in BRANCHES:
        url=branch['base_url']
        original_fetch=base._fetch_theme_times
        def fetch(*args, **kwargs):
            return canonical_response(original_fetch(*args, **kwargs), branch['group_pk'])
        with patch.object(base, '_fetch_theme_times', fetch), patch.multiple(base,BRANCHES=[branch],SITE_URL=url,THEME_API_URL=url+'/reservation/theme',STORAGE_URL=url+'/storage/'):
            base.main(days=days)
if __name__=='__main__':main()
