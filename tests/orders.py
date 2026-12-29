"""Run only on a separate installation. The script creates synthetic orders."""
import os, sys, uuid
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import shared as s
if not os.environ.get('IAS_HOME') or s.url.endswith(':8765') or '--test-orders' not in sys.argv:
    sys.exit('Set separate IAS_HOME and ports, then pass --test-orders')
director=s.login('director')
north=s.login('salon_2')
south=s.login('salon_3')
duty=s.login('duty')
def post(c,path,code=200,body=None):
    r=c.post(s.url+'/api/orders'+path,json=body,timeout=30)
    assert r.status_code==code,(r.status_code,r.text)
    if code==200:
        assert r.json()['published'],r.text
        return r.json()['id']
def view(c,role):
    return c.get(s.url+'/api/view/'+role,timeout=6).json()
def status(n,expected):
    sql=f"""SELECT CASE WHEN cancelled IS NOT NULL THEN 4 WHEN delivered IS NOT NULL THEN 3 WHEN paid IS NOT NULL THEN 2 ELSE 1 END AS status FROM fact_order WHERE deal_id={n}"""
    for c,visible in [(director,True),(north,True),(south,False)]:
        r=c.post(s.gf+'/api/ds/query',json={'queries':[{'refId':'A','datasource':{'uid':'iasmart','type':'grafana-postgresql-datasource'},'format':'table','rawSql':sql}],'from':'0','to':'2000000000000'},timeout=10)
        result=r.json()['results']['A']
        assert 'error' not in result,result.get('error')
        values=(result['frames'][0]['data']['values'] or [[]])[0]
        assert values==([expected] if visible else []),values
    print('Grafana status',expected,'and RLS OK')
before=s.grafana(director,'director')
body=dict(key=str(uuid.uuid4()),name='Тестовый покупатель',phone='+7 000 000-00-01',branch=2,manager=5,brand='Kia',model='Rio',used=True,price=1700000,discount=100000,channel='Салон')
post(duty,'',403,body)
post(south,'',403,body)
post(north,'',422,dict(body,manager=1))
post(north,'',422,dict(body,discount=1700000))
n=post(north,'',body=body)
assert n==post(north,'',body=body)
assert s.grafana(director,'director')==before
status(n,1)
post(south,f'/{n}/pay',404)
post(north,f'/{n}/deliver',409)
post(north,f'/{n}/pay')
post(north,f'/{n}/pay',409)
status(n,2)
assert s.grafana(director,'director')==before
post(director,f'/{n}/deliver')
post(north,f'/{n}/cancel',409)
status(n,3)
assert s.grafana(director,'director')==[before[0]+1,before[1]+1600000]
cid=view(north,'salon_2')['orders'][0]['client']
assert cid not in [x[0] for x in south.get(s.url+'/api/customers').json()['clients']]
for pay in [False,True]:
    n=post(north,'',body=dict(body,key=str(uuid.uuid4()),client=cid,name='',phone=''))
    if pay:post(north,f'/{n}/pay')
    post(north,f'/{n}/cancel')
    post(north,f'/{n}/pay',409)
    status(n,4)
    assert n not in [x[0] for x in view(north,'salon_2')['deals']]
assert s.grafana(director,'director')==[before[0]+1,before[1]+1600000]
print('IAS_ORDERS_PASS')
