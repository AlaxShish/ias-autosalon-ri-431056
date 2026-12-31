"""Read-only integration test against a running local site with initial credentials."""
import os,sys,time,json
from pathlib import Path
import requests
home=Path(os.getenv('IAS_HOME',Path(os.getenv('LOCALAPPDATA',Path.home()))/'IAS-Salon'))
url='http://127.0.0.1:'+os.getenv('IAS_WEB_PORT','8765')
gf='http://127.0.0.1:'+os.getenv('IAS_GF_PORT','3316')
creds=dict(x.split() for x in (home/'Accounts.txt').read_text(encoding='utf-8-sig').splitlines()[1:] if x.strip())
def client():
    c=requests.Session()
    c.trust_env=False
    c.headers['X-IAS']='local'
    return c
def login(role):
    c=client()
    r=c.post(url+'/api/login',json=dict(user=role,password=creds[role]),timeout=10)
    assert r.status_code==200,(role,r.status_code)
    assert c.get(url+'/api/me',timeout=6).json()['role']==role
    assert c.get(gf+'/api/user',timeout=6).json()['login']==role
    return c
def grafana(c,role):
    sql='SELECT count(*) FROM etl_log' if role=='duty' else 'SELECT count(*),sum(net) FROM fact_sale'
    body={'queries':[{'refId':'A','datasource':{'uid':'iasmart','type':'grafana-postgresql-datasource'},'format':'table','rawSql':sql}],'from':'0','to':'2000000000000'}
    r=c.post(gf+'/api/ds/query',json=body,timeout=12)
    assert r.ok,r.status_code
    return [int(v[0]) for v in r.json()['results']['A']['frames'][0]['data']['values']]
def check_stock(c,role,data):
    if role=='duty':
        assert 'stock' not in data and c.get(url+'/api/stock',timeout=6).status_code==403
        return
    cars=data['stock']
    assert len({car['plate'] for car in cars})==len(cars)
    if role.startswith('salon'):
        assert all(car['branch_id']==int(role[-1]) for car in cars)
    sql='SELECT vehicle_id,branch_id,brand,model,plate,used,price,status FROM stock ORDER BY vehicle_id'
    q={'refId':'A','datasource':{'uid':'iasmart','type':'grafana-postgresql-datasource'},'format':'table','rawSql':sql}
    result=c.post(gf+'/api/ds/query',json={'queries':[q],'from':'0','to':'2000000000000'},timeout=12).json()['results']['A']
    assert 'error' not in result,result.get('error')
    actual=list(zip(*result['frames'][0]['data']['values']))
    keys=('vehicle_id','branch_id','brand','model','plate','used','price','status')
    expected=sorted(tuple(car[k] for k in keys) for car in cars)
    assert actual==expected, 'Stock mismatch for '+role

def check():
    c=client()
    assert c.get(url+'/api/view/director',timeout=6).status_code==401
    assert c.post(url+'/api/demo/retry',timeout=6).status_code==401
    assert c.post(url+'/api/login',json={'user':'director','password':'deliberately-invalid'},timeout=8).status_code==401
    for role in creds:
        c=login(role)
        other='director' if role!='director' else 'duty'
        assert c.get(url+'/api/view/'+other,timeout=8).status_code==403
        if role!='director':
            assert c.post(url+'/api/demo/retry',timeout=8).status_code==403
            assert c.post(url+'/api/stop',timeout=8).status_code==403
        data=c.get(url+'/api/view/'+role,timeout=8).json()
        check_stock(c,role,data)
        values=grafana(c,role)
        if role=='duty':
            assert len(data['log'])==min(50,values[0]) and 'deals' not in data
        else:
            if role.startswith('salon'):
                assert all(d[1]==int(role[-1]) for d in data['deals']) and data['leads']==[]
            sold=[d for d in data['deals'] if d[4]]
            assert values==[len(sold),sum(d[5] for d in sold)]
        print(role,values,'OK')
        prev=c.cookies.get('ias_session')
        c.post(url+'/api/logout',timeout=6).raise_for_status()
        assert c.get(url+'/api/me',timeout=6).status_code==401
        assert client().get(gf+'/api/user',cookies={'ias_session':prev},timeout=6).status_code==401
    print('IAS_SHARED_PASS')
if __name__=='__main__':check()
