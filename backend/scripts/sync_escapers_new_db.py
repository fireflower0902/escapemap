"""공식 지점별 도메인을 유지하는 이스케이퍼스 신규 예약처."""
from unittest.mock import patch
from scripts import sync_escapers_db as base
BRANCHES = [
 {'cafe_id':'official_escapers_9','branch_name':'대구동성로점','group_pk':9,'group_phone':'053-710-5222','area':'daegu','address':'대구광역시 중구 동성로6길 22 4층','base_url':'https://escapersd.com'},
 {'cafe_id':'official_escapers_2','branch_name':'홍대2호점','group_pk':2,'group_phone':'010-6672-5216','area':'hongdae','address':'서울특별시 마포구 와우산로17길 19-24 지하1층','base_url':'http://www.escapers.co.kr'},
]
def main(days=6):
    for branch in BRANCHES:
        url=branch['base_url']
        with patch.multiple(base,BRANCHES=[branch],SITE_URL=url,THEME_API_URL=url+'/reservation/theme',STORAGE_URL=url+'/storage/'):
            base.main(days=days)
if __name__=='__main__':main()
