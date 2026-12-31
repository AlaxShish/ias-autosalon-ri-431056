"""Изолированное испытание на синтетическом наборе. Запуск через KT5.cmd."""
import sys,contextlib,secrets,json
from pathlib import Path
out=Path(__file__).resolve().parent
sys.path.insert(0,str(out.parent/'kt3'))
sys.dont_write_bytecode=True
import stand as s
from psycopg import sql
from fastapi.responses import JSONResponse

def run(demo=None, daily=None, store=None):
    report={}
    def check(code, condition, result):
        if not condition: raise AssertionError(code)
        report[code]=result
        print(code,'OK',result)
    def denied(code,db,query):
        try:
            db.execute(query)
        except s.pg.errors.InsufficientPrivilege as err:
            check(code,err.sqlstate=='42501',err.sqlstate)
        else: raise AssertionError(code)
    with (store.cluster() if store else s.cluster()) as connect,contextlib.ExitStack() as stack:
        admin=stack.enter_context(connect('mart'))
        roles={'crm':['crm_reader'],'sales':['sales_reader'],
               'mart':['loader','director','duty','salon_1','salon_2','salon_3']}
        passwords=store.keys['db'] if store else {}
        if store is None or store.fresh:
            for name,users in roles.items():
                admin.execute(sql.SQL('REVOKE CONNECT ON DATABASE {} FROM PUBLIC').format(sql.Identifier(name)))
                for user in users:
                    passwords.setdefault(user,secrets.token_urlsafe(32))
                    admin.execute(sql.SQL('CREATE ROLE {} LOGIN PASSWORD {}').format(sql.Identifier(user),sql.Literal(passwords[user])))
                    admin.execute(sql.SQL('GRANT CONNECT ON DATABASE {} TO {}').format(sql.Identifier(name),sql.Identifier(user)))
            for name in ['crm','sales']:
                with connect(name) as a:
                    a.execute(sql.SQL('GRANT SELECT ON api TO {}').format(sql.Identifier(name+'_reader')))
                    if name=='sales':a.execute('GRANT SELECT ON branch TO sales_reader')
            admin.execute((out/'access.sql').read_text(encoding='utf8'))
        def login(name,user):
            return s.pg.connect(host='127.0.0.1',port=admin.info.port,dbname=name,user=user,
                                password=passwords[user],autocommit=True)
        def source(name):return login(name,name+'_reader')
        def session(user):return stack.enter_context(login('mart',user))
        if store:
            import orders
            orders.migrate(connect)
            store.connect=connect
        crm=s.service(source,'crm',s.Lead)
        sales=s.service(source,'sales',orders.WebDeal if store else s.Deal)
        if store:
            @sales.get('/v2/stock',response_model=list[orders.inventory.Car])
            def stock(offset:int=s.Query(0,ge=0),limit:int=s.Query(100,ge=1,le=100)):
                with source('sales') as conn,conn.cursor(row_factory=s.dict_row) as cur:
                    return cur.execute('SELECT * FROM stock_api ORDER BY vehicle_id LIMIT %s OFFSET %s',(limit,offset)).fetchall()

        @sales.get('/v2/branches',response_model=list[s.Branch])
        def branches(offset:int=s.Query(0,ge=0),limit:int=s.Query(100,ge=1,le=100)):
            with source('sales') as conn,conn.cursor(row_factory=s.dict_row) as cur:
                return cur.execute('SELECT * FROM branch ORDER BY branch_id LIMIT %s OFFSET %s',(limit,offset)).fetchall()
        outage=False
        failures=[]
        def protect(app,key):
            @app.middleware('http')
            async def authorize(req,call_next):
                if not secrets.compare_digest(req.headers.get('authorization','').encode(),('Bearer '+key).encode()):
                    return JSONResponse({'detail':'Unauthorized'},status_code=401)
                if outage and req.url.path=='/v1/sales':
                    failures.append(s.time.monotonic())
                    return JSONResponse({'detail':'test'},status_code=503)
                return await call_next(req)
        urls=[]; keys={}
        for app in [crm,sales]:
            key=secrets.token_urlsafe(32)
            protect(app,key)
            schema=app.openapi()
            schema['components']['securitySchemes']={'SessionToken':{'type':'http','scheme':'bearer'}}
            schema['security']=[{'SessionToken':[]}]
            for route in schema['paths'].values():
                route['get']['responses']['401']={'description':'Отсутствует или неверен токен сервиса'}
            if demo and getattr(demo,'export_contracts',False):
                file=Path(s.os.getenv('IAS_RESULTS_DIR',out.parent/'kt6'))/(app.title+'.openapi.json')
                file.write_text(json.dumps(schema,ensure_ascii=False,indent=2),encoding='utf8')
            url=stack.enter_context(s.serve(app))
            keys[url]=key
            urls.append(url)
        http=stack.enter_context(s.requests.Session())
        http.trust_env=False
        def fetch(url,key=None,**params):
            headers={'Authorization':'Bearer '+key} if key else {}
            return http.get(url,params=params,headers=headers,allow_redirects=False,timeout=3)
        paths=[urls[0]+'/v1/crm',urls[1]+'/v1/sales',urls[1]+'/v2/branches']
        codes=[fetch(p).status_code for p in paths]
        check('P01',codes==[401]*3,codes)
        check('P02',fetch(paths[1],keys[urls[0]]).status_code==401,'401')
        check('P03',fetch(paths[0],keys[urls[0]],limit=101).status_code==422,'422')
        class Client(s.Breaker):
            def request(self,url,offset):
                base=url.split('/v',1)[0]
                return fetch(url,keys[base],offset=offset,limit=100)
        clients={model:Client() for model in (s.Lead,s.Deal,s.Branch)}
        if store:clients[orders.inventory.Car]=Client()
        def reader(url,model):return s.read(url,model,clients[model])
        loader=session('loader');director=session('director');duty=session('duty')
        def publish(reader=reader,inject=False):
            if store:orders.sync_crm(connect)
            s.publish(loader,urls,reader=reader,inject=inject,with_directory=True,
                      order_sink=orders.save_orders if store else None,
                      stock_model=orders.inventory.Car if store else None)
        def totals():return director.execute('SELECT count(*),sum(net) FROM fact_sale').fetchone()
        if store:
            if store.fresh:
                store.initialize(connect,publish)
            elif orders.pending(connect):publish()
            return demo(admin,passwords,publish,totals,lambda action: store.change(connect,action))
        publish()
        check('P04',totals()==(206,366723000),totals())
        for i,expected in enumerate([67,69,70],1):
            db=session('salon_'+str(i))
            counts=[db.execute(f'SELECT count(*) FROM {table} WHERE {column}<>%s',(i,)).fetchone()[0]
                    for table,column in [('fact_deal','branch_id'),('fact_lead','origin_id'),('dim_branch','branch_id'),('fact_sale','branch_id')]]
            summary=db.execute('SELECT units FROM sales_summary').fetchall()
            own=db.execute('SELECT count(*) FROM fact_lead').fetchone()[0]
            check('P0'+str(4+i),counts==[0]*4 and summary==[(expected,)] and own==200,
                  {'other_rows':counts,'sales':summary[0][0],'leads':own})
        denied('P08',duty,'SELECT count(*) FROM fact_deal')
        denied('P09',director,'SELECT * FROM etl_log')
        denied('P10',db,'UPDATE fact_deal SET net=net WHERE false')
        denied('P11',loader,'DELETE FROM etl_log WHERE false')
        with source('crm') as cr:denied('P12',cr,'SELECT * FROM client')
        with source('sales') as sa:denied('P13',sa,'SELECT * FROM vehicle')
        try:publish(inject=True)
        except s.pg.errors.ForeignKeyViolation:pass
        else:raise AssertionError('FK')
        check('P14',totals()==(206,366723000),totals())
        def mismatch(url,model):
            rows=reader(url,model)
            if model==s.Branch:rows[0]['branch']='Контроль'
            return rows
        try:publish(mismatch)
        except ValueError as err:
            if 'справочник' not in str(err):raise
        else:raise AssertionError('directory')
        check('P15',totals()==(206,366723000),totals())
        publish()
        log=duty.execute('SELECT actor,status,detail FROM etl_log ORDER BY run_id').fetchall()
        check('P16',log==[('loader','ok',None),('loader','error','ForeignKeyViolation'),
                          ('loader','error','ValueError'),('loader','ok',None)],log)
        check('P17',totals()==(206,366723000),totals())
        check('P18',all(field not in row for url,k,field in [(paths[0],urls[0],'client_id'),(paths[1],urls[1],'vin')]
                        for row in fetch(url,keys[k],limit=1).json()),'client_id, vin absent')
        check('P19',director.execute("SELECT count(*) FROM fact_deal WHERE paid IS NOT NULL AND delivered IS NULL").fetchone()==(34,),34)
        if daily is not None:
            return daily(connect,loader,urls,reader,director,duty)
        if demo:
            def handover(action="n"):
                with connect('sales') as operational:
                    if action=="u":
                        return operational.execute("UPDATE deal SET delivered=NULL WHERE deal_id=1 AND delivered IS NOT NULL").rowcount
                    if action=="r":
                        return operational.execute("UPDATE deal SET delivered=NULL,paid=NULL WHERE deal_id=1 AND paid IS NOT NULL").rowcount
                    return operational.execute("UPDATE deal SET paid=date '2026-09-02',delivered=date '2026-09-03' WHERE deal_id=1 AND delivered IS NULL").rowcount
            return demo(admin,passwords,publish,totals,handover)
        outage=True
        try:publish()
        except s.requests.HTTPError:pass
        else:raise AssertionError('Expected 503')
        check('P20',len(failures)==3 and totals()==(206,366723000),len(failures))
        try:publish()
        except RuntimeError as err:
            if '30' not in str(err):raise
        else:raise AssertionError('Expected pause')
        check('P21',len(failures)==3 and totals()==(206,366723000),'no further Sales requests')
        print('Контрольная пауза 30 с',flush=True)
        s.time.sleep(max(0,clients[s.Deal].until-s.time.monotonic())+.05)
        outage=False
        publish()
        check('P22',clients[s.Deal].errors==0 and totals()==(206,366723000) and s.time.monotonic()-failures[-1]>=30,totals())
        statuses=duty.execute('SELECT actor,status,detail FROM etl_log ORDER BY run_id DESC LIMIT 3').fetchall()
        check('P23',statuses==[('loader','ok',None),('loader','error','RuntimeError'),('loader','error','HTTPError')],statuses)
        denied('P24',loader,'UPDATE etl_log SET status=status WHERE false')
    (Path(s.os.getenv('IAS_RESULTS_DIR',out))/'results.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf8')
if __name__=='__main__':run()
