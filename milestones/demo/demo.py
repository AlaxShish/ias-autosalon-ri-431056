"""Два независимых тестовых API. Все данные искусственные."""
import json, sqlite3, socket, time, threading, tempfile, contextlib
from pathlib import Path
from datetime import date,timedelta
from typing import Optional
import requests, uvicorn, jsonschema
from fastapi import FastAPI,Query
from pydantic import BaseModel,Field
from tenacity import retry,stop_after_attempt,wait_fixed,retry_if_exception_type

class Lead(BaseModel):
    lead_id:int
    opened:date
    channel:str

class Deal(BaseModel):
    deal_id:int
    lead_id:int
    branch:str
    manager:str
    paid:Optional[date]
    delivered:Optional[date]
    price:int=Field(gt=0)
    discount:int=Field(ge=0)

def source(folder,name,model):
    path=folder/(name+'.db')
    day=date(2026,9,1)
    with contextlib.closing(sqlite3.connect(path)) as db:
        if name=='crm':
            db.executescript('''CREATE TABLE clients(id INTEGER PRIMARY KEY);
            CREATE TABLE leads(lead_id INTEGER PRIMARY KEY, client_id INTEGER REFERENCES clients, opened TEXT, channel TEXT);
            CREATE VIEW api AS SELECT lead_id,opened,channel FROM leads;''')
            db.executemany('INSERT INTO clients VALUES(?)',[(i,) for i in range(400)])
            for i in range(600):
                db.execute('INSERT INTO leads VALUES(?,?,?,?)',(i,i%400,str(day+timedelta(days=i%60)),['Сайт','Салон','Приложение'][i//7%3]))
        else:
            db.executescript('''CREATE TABLE branches(id INTEGER PRIMARY KEY,branch TEXT);
            CREATE TABLE deals(deal_id INTEGER PRIMARY KEY,lead_id INTEGER,branch_id INTEGER REFERENCES branches,manager TEXT,paid TEXT,delivered TEXT,price INTEGER,discount INTEGER);
            CREATE VIEW api AS SELECT deal_id,lead_id,branch,manager,paid,delivered,price,discount FROM deals JOIN branches ON branch_id=id;''')
            db.executemany('INSERT INTO branches VALUES(?,?)',enumerate(['Центр','Север','Юг']))
            for i in range(0,600,2):
                paid=day+timedelta(days=i%60+1)
                db.execute('INSERT INTO deals VALUES(?,?,?,?,?,?,?,?)',(i+1,i,i//8%3,'М'+str(i//8%6+1),str(paid) if i%10 else None,str(paid+timedelta(days=2)) if i%10 and i%14 else None,1500000+i*1000,i%9*5000))
        db.commit()
    app=FastAPI(title=name,version='1.0')
    @app.get('/v1/'+name,response_model=list[model])
    def page(offset:int=Query(0,ge=0),limit:int=Query(100,ge=1,le=100)):
        with contextlib.closing(sqlite3.connect(path)) as db:
            db.row_factory=sqlite3.Row
            return [dict(r) for r in db.execute('SELECT * FROM api ORDER BY 1 LIMIT ? OFFSET ?',(limit,offset))]
    return app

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
    def __init__(self):
        self.errors=0
        self.until=0
    @retry(stop=stop_after_attempt(3),wait=wait_fixed(.1),retry=retry_if_exception_type(requests.RequestException),reraise=True)
    def get(self,url,offset):
        if time.monotonic()<self.until: raise RuntimeError('Пауза 30 с')
        try:
            r=requests.get(url,params={'offset':offset,'limit':100},timeout=3)
            if r.status_code>=500: r.raise_for_status()
        except requests.RequestException:
            self.errors+=1
            if self.errors>=3:self.until=time.monotonic()+30
            raise
        if r.status_code!=200: raise ValueError(r.status_code)
        self.errors=0
        return r.json()

def read(url,model):
    rows=[]
    validate=jsonschema.Draft202012Validator(model.model_json_schema())
    client=Breaker()
    while True:
        batch=client.get(url,len(rows))
        for row in batch:
            validate.validate(row)
            model.model_validate(row)
        rows.extend(batch)
        if len(batch)<100:return rows

def load(db,urls):
    leads=read(urls[0]+'/v1/crm',Lead)
    deals=read(urls[1]+'/v1/sales',Deal)
    with db:
        db.execute('DELETE FROM fact_sale')
        db.execute('DELETE FROM dim_lead')
        db.executemany('INSERT INTO dim_lead VALUES(:lead_id,:opened,:channel)',leads)
        for d in deals:
            if not d['delivered']:continue
            if not d['paid'] or d['paid']>d['delivered'] or d['price']<d['discount']:raise ValueError(d)
            db.execute('INSERT INTO fact_sale VALUES(:deal_id,:lead_id,:branch,:manager,:delivered,:price-:discount)',d)
    return db.execute('SELECT branch,count(*),sum(net),round(avg(net),2) FROM fact_sale GROUP BY branch ORDER BY branch').fetchall()

def main():
    with tempfile.TemporaryDirectory() as tmp,contextlib.ExitStack() as stack:
        urls=[]
        for name,model in [('crm',Lead),('sales',Deal)]:
            app=source(Path(tmp),name,model)
            Path(name+'.openapi.json').write_text(json.dumps(app.openapi(),indent=2,ensure_ascii=False),encoding='utf8')
            urls.append(stack.enter_context(serve(app)))
        db=stack.enter_context(contextlib.closing(sqlite3.connect('demo.sqlite')))
        db.executescript(Path('schema.sql').read_text())
        result=load(db,urls)
        assert result==load(db,urls)
        assert db.execute('SELECT count(*) FROM dim_lead').fetchone()==(600,)
        assert sum(r[1] for r in result)==sum(1 for i in range(0,600,2) if i%10 and i%14)
        assert sum(r[2] for r in result)==sum(1500000+i*1000-i%9*5000 for i in range(0,600,2) if i%10 and i%14)
        print('Филиал | Выдачи | Сумма, руб. | Средний чек, руб.')
        for row in result:print(*row,sep=' | ')
        print('Повторная загрузка и сверка итогов прошли успешно.')
if __name__=='__main__':
    import os
    os.chdir(Path(__file__).resolve().parent)
    main()
