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
    visible_in_grafana(sql,expected)
    print('Grafana status',expected,'and RLS OK')

def visible_in_grafana(sql,expected):
    for c,visible in [(director,True),(north,True),(south,False)]:
        r=c.post(s.gf+'/api/ds/query',json={'queries':[{'refId':'A','datasource':{'uid':'iasmart','type':'grafana-postgresql-datasource'},'format':'table','rawSql':sql}],'from':'0','to':'2000000000000'},timeout=10)
        result=r.json()['results']['A']
        assert 'error' not in result,result.get('error')
        values=(result['frames'][0]['data']['values'] or [[]])[0]
        assert values==([expected] if visible else []),values

def check_car(vid,state):
    cars=north.get(s.url+'/api/stock',timeout=6).json()['cars']
    assert all(c['branch_id']==2 for c in cars)
    car=next(c for c in cars if c['vehicle_id']==vid)
    assert car['status']==state
    visible_in_grafana(f"SELECT vehicle_id FROM stock WHERE vehicle_id={vid} AND status='{state}' AND plate='{car['plate']}'",vid)
    print('Inventory',vid,car['plate'],state,'OK')

def receive(user,body,expected):
    r=user.post(s.url+'/api/stock',json=body,timeout=30)
    assert r.status_code==expected,(r.status_code,r.text)
    if expected==200:
        assert r.json()['published']
        return r.json()['id']

assert duty.get(s.url+'/api/stock',timeout=6).status_code==403
used={c['plate'] for c in director.get(s.url+'/api/stock',timeout=6).json()['cars']}
numbers=(f'Р{i:03d}КМ196' for i in range(1,1000) if f'Р{i:03d}КМ196' not in used)
car=dict(plate=next(numbers),branch=2,brand='Kia',model='Rio',used=True,price=1700000)
receive(south,car,403)
receive(duty,car,403)
receive(north,dict(car,plate='12345'),422)
first=receive(north,car,200)
receive(director,dict(car,branch=3,plate='P'+car['plate'][1:4]+'KM 196'),409)
second=receive(north,dict(car,plate=next(numbers)),200)
check_car(first,'available')
before=s.grafana(director,'director')
body=dict(vehicle_id=first,key=str(uuid.uuid4()),name='Тестовый покупатель',phone='+7 000 000-00-01',branch=2,manager=5,brand='Kia',model='Rio',used=True,price=1700000,discount=100000,channel='Салон')
post(duty,'',403,body)
post(south,'',403,body)
post(north,'',422,dict(body,manager=1))
post(north,'',422,dict(body,discount=1700000))
post(director,'',404,dict(body,branch=3,manager=3))
post(north,'',422,dict(body,model='Sportage'))
n=post(north,'',body=body)
check_car(first,'reserved')
post(north,'',409,dict(body,key=str(uuid.uuid4())))
assert n==post(north,'',body=body)
assert s.grafana(director,'director')==before
status(n,1)
post(south,f'/{n}/pay',404)
post(north,f'/{n}/deliver',409)
post(north,f'/{n}/pay')
post(north,f'/{n}/pay',409)
status(n,2)
check_car(first,'paid')
assert s.grafana(director,'director')==before
post(director,f'/{n}/deliver')
post(north,f'/{n}/cancel',409)
status(n,3)
check_car(first,'delivered')
post(north,'',409,dict(body,key=str(uuid.uuid4())))
assert s.grafana(director,'director')==[before[0]+1,before[1]+1600000]
cid=view(north,'salon_2')['orders'][0]['client']
assert cid not in [x[0] for x in south.get(s.url+'/api/customers').json()['clients']]
for pay in [False,True]:
    n=post(north,'',body=dict(body,vehicle_id=second,key=str(uuid.uuid4()),client=cid,name='',phone=''))
    if pay:post(north,f'/{n}/pay')
    post(north,f'/{n}/cancel')
    post(north,f'/{n}/pay',409)
    status(n,4)
    check_car(second,'available')
    assert n not in [x[0] for x in view(north,'salon_2')['deals']]
assert s.grafana(director,'director')==[before[0]+1,before[1]+1600000]
print('IAS_ORDERS_PASS')
