"""Два независимых тестовых API. Все данные искусственные."""
import json, sqlite3, socket, time, threading, tempfile, contextlib
from pathlib import Path
from datetime import date,timedelta
from typing import Optional
import requests, uvicorn, jsonschema
from fastapi import FastAPI,Query
from pydantic import BaseModel,Field
from tenacity import retry,stop_after_attempt,wait_fixed,retry_if_exception_type

class Branch(BaseModel):
    branch_id:int
    branch:str

class Lead(BaseModel):
    lead_id:int
    opened:date
    channel:str
    origin_id:int

class Deal(BaseModel):
    deal_id:int
    lead_id:int
    branch:str
    branch_id:int
    manager_id:int
    vehicle_id:int
    model:str
    used:bool
    manager:str
    paid:Optional[date]
    delivered:Optional[date]
    price:int=Field(gt=0)
    discount:int=Field(ge=0)

@contextlib.contextmanager
def serve(app):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        server=uvicorn.Server(uvicorn.Config(app,log_level='error'))
        thread=threading.Thread(target=server.run,kwargs={'sockets':[sock]},daemon=True)
        thread.start()
        try:
            for _ in range(200):
                if server.started: break
                time.sleep(.025)
            else: raise RuntimeError('API не запустился')
            yield 'http://127.0.0.1:'+str(sock.getsockname()[1])
        finally:
            server.should_exit=True
            thread.join(3)

class Breaker:
    def request(self,url,offset):
        return requests.get(url,params={"offset":offset,"limit":100},timeout=3)
    def __init__(self):
        self.errors=0
        self.until=0
    @retry(stop=stop_after_attempt(3),wait=wait_fixed(.1),retry=retry_if_exception_type(requests.RequestException),reraise=True)
    def get(self,url,offset):
        if time.monotonic()<self.until: raise RuntimeError('Пауза 30 с')
        try:
            r=self.request(url,offset)
            if r.status_code>=500: r.raise_for_status()
        except requests.RequestException:
            self.errors+=1
            if self.errors>=3:self.until=time.monotonic()+30
            raise
        if r.status_code!=200: raise ValueError(r.status_code)
        self.errors=0
        return r.json()

def read(url,model,client=None):
    rows=[]
    validate=jsonschema.Draft202012Validator(model.model_json_schema())
    client=client or Breaker()
    while True:
        batch=client.get(url,len(rows))
        for row in batch:
            validate.validate(row)
            model.model_validate(row)
        rows.extend(batch)
        if len(batch)<100:return rows

import os,secrets,subprocess,shutil
import psycopg as pg
from psycopg.rows import dict_row
from datetime import datetime,timezone
os.chdir(Path(__file__).resolve().parent)

@contextlib.contextmanager
def cluster(bootstrap=True):
    local=Path('../../../pgsql/bin').resolve()
    exe=Path(os.environ.get('PGBIN',str(local if local.exists() else Path(shutil.which('initdb') or '.').parent)))
    with tempfile.TemporaryDirectory(prefix='ias_') as folder:
        folder=Path(folder)
        secret=secrets.token_urlsafe(24)
        pwd=folder/'pass'
        pwd.write_text(secret)
        data=folder/'data'
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0))
            port=sock.getsockname()[1]
        def call(name,*args):
            subprocess.run([exe/(name+('.exe' if os.name=='nt' else '')),'-D',data,*args],check=True,stdout=subprocess.DEVNULL)
        call('initdb','-U','ias','-A','scram-sha-256','--pwfile',pwd,'--no-locale','-E','UTF8')
        pwd.unlink()
        call('pg_ctl','-l',folder/'log','-o',f'-h 127.0.0.1 -p {port}','-w','start')
        try:
            def connect(name):
                return pg.connect(dbname=name,host='127.0.0.1',port=port,user='ias',password=secret,autocommit=True)
            with connect('postgres') as admin:
                for n in (('crm','sales','mart') if bootstrap else ()):
                    admin.execute('CREATE DATABASE '+n)
                    with connect(n) as db:db.execute(Path(n+'.sql').read_text(encoding='utf8'))
            yield connect
        finally:call('pg_ctl','-m','fast','-w','stop')

def service(connect,name,model):
    app=FastAPI(title=name,version='1.1')
    @app.get('/v1/'+name,response_model=list[model])
    def page(offset:int=Query(0,ge=0),limit:int=Query(100,ge=1,le=100)):
        with connect(name) as conn,conn.cursor(row_factory=dict_row) as cur:
            return cur.execute('SELECT * FROM api ORDER BY 1 LIMIT %s OFFSET %s',(limit,offset)).fetchall()
    return app

def publish(db,urls,inject=False,reader=read,with_directory=False,calendar_start=date(2026,9,1),order_sink=None,stock_model=None):
    started=datetime.now(timezone.utc)
    try:
        leads=reader(urls[0]+'/v1/crm',Lead)
        deals=reader(urls[1]+'/v1/sales',Deal)
        if with_directory:
            directory=reader(urls[1]+'/v2/branches',Branch)
            lookup={r['branch_id']:r['branch'] for r in directory}
            if any(lookup.get(r['branch_id'])!=r['branch'] for r in deals):
                raise ValueError('Несогласованный справочник филиалов')
        calendar_end=calendar_start+timedelta(days=90)
        if order_sink:
            cars=reader(urls[1]+'/v2/stock',stock_model)
            active={d['vehicle_id']:(d['deal_id'],d['branch_id']) for d in deals if not d.get('cancelled')}
            linked={v['vehicle_id']:(v['deal_id'],v['branch_id']) for v in cars if v['deal_id'] is not None}
            if active!=linked:raise ValueError('Остатки салонов не совпадают с договорами')
            days=[date.fromisoformat(x['opened']) for x in leads]
            days.extend(date.fromisoformat(d[k]) for d in deals for k in ('paid','delivered','cancelled') if d.get(k))
            calendar_end=max([calendar_end,*days])
        if inject:deals[0]['lead_id']=-1
        opened={l['lead_id']:l['opened'] for l in leads}
        with db.transaction(),db.cursor() as c:
            if order_sink:
                order_sink(c,deals,cars)
                deals=[d for d in deals if not d.get('cancelled')]
            c.execute('TRUNCATE fact_deal,fact_lead,dim_day,dim_branch,dim_manager,dim_vehicle')
            c.execute("""INSERT INTO dim_day SELECT x::date,date_trunc('month',x)::date
              FROM generate_series(%s::date,%s::date,interval '1 day') x""",(calendar_start,calendar_end))
            for table,cols in [('branch','branch_id branch'),('manager','manager_id manager'),('vehicle','vehicle_id model used')]:
                source=directory if with_directory and table=='branch' else deals
                values={tuple(r[k] for k in cols.split()) for r in source}
                c.executemany('INSERT INTO dim_'+table+' VALUES('+','.join(['%s']*len(cols.split()))+')',sorted(values))
            for lead in leads: c.execute('INSERT INTO fact_lead VALUES(%(lead_id)s,%(opened)s,%(channel)s,%(origin_id)s)',lead)
            for d in deals:
                if d['paid'] and d['paid']<opened.get(d['lead_id'],''):raise ValueError('Оплата до обращения')
            for row in deals: c.execute("""INSERT INTO fact_deal VALUES(%(deal_id)s,%(lead_id)s,%(branch_id)s,%(manager_id)s,
            %(vehicle_id)s,%(paid)s,%(delivered)s,%(price)s-%(discount)s)""",row)
            c.execute("INSERT INTO etl_log(snapshot_at,status) VALUES(%s,'ok')",(started,))
    except Exception as e:
        db.execute("INSERT INTO etl_log(snapshot_at,status,detail) VALUES(%s,'error',%s)",(started,type(e).__name__))
        raise

def main():
    with cluster() as connect,contextlib.ExitStack() as stack:
        urls=[]
        for name,model in [('crm',Lead),('sales',Deal)]:
            app=service(connect,name,model)
            Path(name+'.openapi.json').write_text(json.dumps(app.openapi(),indent=2,ensure_ascii=False),encoding='utf8')
            urls.append(stack.enter_context(serve(app)))
        db=stack.enter_context(connect('mart'))
        def summary():return db.execute('SELECT * FROM sales_summary ORDER BY branch').fetchall()
        publish(db,urls)
        original=summary()
        publish(db,urls)
        assert original==summary()
        try:publish(db,urls,True)
        except pg.errors.ForeignKeyViolation:pass
        else:raise AssertionError('missing FK check')
        assert original==summary()
        assert db.execute('SELECT count(*),sum(net) FROM fact_sale').fetchone()==(206,366723000)
        assert db.execute('SELECT count(*) FROM fact_lead').fetchone()==(600,)
        assert db.execute('SELECT count(*) FROM fact_deal').fetchone()==(300,)
        lines=['PostgreSQL '+db.execute('SHOW server_version').fetchone()[0],'CRM 600 | Sales 300 | Delivered 206 | RUB 366723000','Repeat OK | FK rollback OK']
        for q in Path('kpi.sql').read_text(encoding='utf8').split(';'):
            if q.strip():
                lines.append(q.strip().splitlines()[0])
                rows=db.execute(q).fetchall()
                if 'K4' in q:assert rows==[(34,)]
                if 'K5' in q:assert sum(r[2] for r in rows)==600 and any(r[:3]==('Сайт',2,58) and float(r[3])==41.38 for r in rows)
                lines.extend(' | '.join(map(str,row)) for row in rows)
        lines.extend(str(r) for r in db.execute('SELECT run_id,status,detail FROM etl_log ORDER BY 1'))
        print('\n'.join(lines))
        Path('results.txt').write_text('\n'.join(lines),encoding='utf8')
if __name__=='__main__':main()





