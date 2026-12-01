"""Insert official-source catalog records without creating reservation availability."""
import argparse, asyncio, json, re
from pathlib import Path
from urllib.parse import urlsplit
from app.supabase_storage import connect
from app.firestore_db import _theme_doc_id
ROOT=Path(__file__).resolve().parents[1]
def identity(c):
    return re.sub(r'[^\w]','',c['name']+(c.get('branch_name') or '')).casefold()
def validate(plan):
    seen=set()
    for c in plan['cafes']:
        if c['id'] in seen: raise ValueError('duplicate cafe ID')
        seen.add(c['id'])
        if not(c['address'] and c['area'] and c['verification_status']=='official_listing_verified'): raise ValueError('unverified cafe')
        if not c['verification_sources'] or any(urlsplit(u).scheme not in ('http','https') or not urlsplit(u).netloc for u in c['verification_sources']): raise ValueError('invalid official source')
        names=[t['name'] for t in c['themes']]
        if not names or len(names)!=len(set(names)) or any(not 0<len(n)<=120 for n in names): raise ValueError('invalid theme titles')
        if c.get('engine') is not None or c.get('crawled') is not False: raise ValueError('unverified crawler')
    return plan
async def run(path,apply):
    plan=validate(json.loads(path.read_text())); conn=await connect()
    try:
        async with conn.transaction():
            await conn.execute('SELECT pg_advisory_xact_lock(824712504)')
            existing={r['id']:dict(r) for r in await conn.fetch('SELECT id,name,branch_name,address,is_active,metadata FROM escape.cafes')}
            for c in plan['cafes']:
                if c['id'] in existing and (identity(c)!=identity(existing[c['id']]) or not existing[c['id']]['is_active']): raise ValueError('existing ID conflict')
                for old in existing.values():
                    if old['id']!=c['id'] and identity(old)==identity(c): raise ValueError('existing cafe: '+old['id'])
            for a in plan['existing_aliases']:
                if not existing[a['cafe_id']]['is_active']: raise ValueError('inactive alias target')
            result={'new_cafes':sum(c['id'] not in existing for c in plan['cafes']),'planned_themes':sum(len(c['themes']) for c in plan['cafes']),'alias_cafes':len(plan['existing_aliases']),'applied':apply}
            if apply:
                for c in plan['cafes']:
                    meta={k:v for k,v in c.items() if k!='themes'}
                    await conn.execute('''INSERT INTO escape.cafes(id,name,branch_name,address,area,is_active,website_url,engine,metadata) VALUES($1,$2,$3,$4,$5,true,$6,NULL,$7::jsonb) ON CONFLICT(id) DO NOTHING''',c['id'],c['name'],c['branch_name'],c['address'],c['area'],c['website_url'],json.dumps(meta,ensure_ascii=False))
                    for t in c['themes']:
                        tid=_theme_doc_id(c['id'],t['name']);tm=dict(t,id=tid,cafe_id=c['id'],is_active=True,verification_sources=c['verification_sources'],verified_at=plan['verified_at'])
                        await conn.execute('INSERT INTO escape.themes(id,cafe_id,name,is_active,metadata) VALUES($1,$2,$3,true,$4::jsonb) ON CONFLICT(id) DO NOTHING',tid,c['id'],t['name'],json.dumps(tm,ensure_ascii=False))
                for a in plan['existing_aliases']:
                    old=existing[a['cafe_id']]['metadata'];old=json.loads(old) if isinstance(old,str) else old
                    aliases=sorted(set(old.get('aliases',[])+a['aliases']))
                    await conn.execute('UPDATE escape.cafes SET metadata=metadata || $2::jsonb,updated_at=now() WHERE id=$1',a['cafe_id'],json.dumps({'aliases':aliases},ensure_ascii=False))
        if apply:
            f=ROOT/'data/cafe-directory.json';data=json.loads(f.read_text());byid={c['id']:c for c in data['cafes']}
            for c in plan['cafes']: byid.setdefault(c['id'],{k:v for k,v in c.items() if k!='themes'})
            for a in plan['existing_aliases']:
                if a['cafe_id'] in byid:
                    c=byid[a['cafe_id']];c['aliases']=sorted(set(c.get('aliases',[])+a['aliases']))
            data['cafes']=sorted(byid.values(),key=lambda c:c['id']);f.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')
        print(json.dumps(result,ensure_ascii=False))
    finally: await conn.close()
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('plan',type=Path);p.add_argument('--apply',action='store_true');a=p.parse_args();asyncio.run(run(a.plan,a.apply))
