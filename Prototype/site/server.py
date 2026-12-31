"""Локальный учебный интерфейс к стенду КТ5. Только для синтетических данных."""
import os, sys, threading, time, webbrowser, socket
from pathlib import Path
from typing import Literal
root = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0,str(root.parent/'kt5'))
sys.path.insert(0,str(root))
import test_kt5 as lab
import runtime,requests,orders
from pydantic import BaseModel,SecretStr
from fastapi import Depends
from fastapi.exceptions import RequestValidationError
import uvicorn
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import FileResponse, Response

profiles = Literal['director','salon_1','salon_2','salon_3','duty']
host = '127.0.0.1'
port = int(os.getenv('IAS_WEB_PORT','8765'))
url = f'http://{host}:{port}'
lock = threading.Lock()

class Credentials(BaseModel):
    user: str
    password: SecretStr

def serve(admin,passwords,publish,totals,handover):
    with runtime.grafana(admin,passwords,store.keys) as (gf,accounts):
        launch(admin,passwords,publish,totals,handover,gf,accounts)

def launch(admin,passwords,publish,totals,handover,gf,accounts):
    app = FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
    server = uvicorn.Server(uvicorn.Config(app,host=host,port=port,access_log=False,proxy_headers=False))

    @app.middleware('http')
    async def local(req: Request, call_next):
        h = req.headers
        if h.get('host') != f'{host}:{port}' or h.get('origin',url) != url:
            return Response(status_code=403)
        if req.url.path.startswith('/api/') and h.get('x-ias') != 'local':
            return Response(status_code=403)
        result = await call_next(req)
        result.headers['Cache-Control']='no-store'
        result.headers['Content-Security-Policy']="default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'"
        return result

    @app.get('/')
    def index(): return FileResponse(root/'index.html')
    @app.get('/app.js')
    def js(): return FileResponse(root/'app.js',media_type='text/javascript')
    @app.get('/style.css')
    def css(): return FileResponse(root/'style.css',media_type='text/css')
    @app.get('/favicon.ico')
    def favicon():
        return Response('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 42 32"><path fill="#356ef0" d="M0 29 15 3h10L10 29z M14 29 27 6l14 23H30l-4-7-4 7z"/></svg>',media_type='image/svg+xml')
    @app.get('/health')
    def health(): return {'service':'ias-salon-kt7'}

    @app.exception_handler(RequestValidationError)
    async def invalid(req,exc):
        return Response(status_code=400)

    def graf(path,req=None,body=None):
        with requests.Session() as client:
            client.trust_env=False
            try:
                return client.request('POST' if body else 'GET',gf+path,json=body,
                    cookies={'ias_session':req.cookies.get('ias_session','')} if req else {},
                    allow_redirects=False,timeout=5)
            except requests.RequestException:
                raise HTTPException(503)

    def cookie(res,r):
        if r.cookies.get('ias_session'):
            res.set_cookie('ias_session',r.cookies['ias_session'],httponly=True,samesite='strict',path='/')

    def current(request:Request,response:Response):
        if not request.cookies.get('ias_session'):raise HTTPException(401)
        r=graf('/api/user',request)
        if r.status_code!=200:raise HTTPException(401)
        person=r.json()
        user=person.get('login')
        if user not in accounts or accounts[user]['id']!=person['id'] or accounts[user]['org']!=person['orgId']:
            raise HTTPException(403)
        cookie(response,r)
        return user

    def director(user=Depends(current)):
        if user!='director':raise HTTPException(403)
        return user

    @app.post('/api/login')
    def login(c:Credentials,response:Response):
        if c.user not in accounts:raise HTTPException(401)
        r=graf('/login',body={'user':c.user,'password':c.password.get_secret_value()})
        if r.status_code!=200 or not r.cookies.get('ias_session'):raise HTTPException(401)
        cookie(response,r)
        return {'ok':True}

    @app.post('/api/logout')
    def logout(request:Request,response:Response):
        graf('/logout',request)
        response.delete_cookie('ias_session',path='/')
        return {'ok':True}

    @app.get('/api/me')
    def me(user=Depends(current)):
        return {'role':user,'dashboard':gf+accounts[user]['path']}

    orders.register(app,store.connect,publish,lock,current)

    @app.get('/api/view/{role}')
    def view(role:profiles,user=Depends(current)):
        if role!=user:raise HTTPException(403)
        with lock,lab.s.pg.connect(host=host,port=admin.info.port,dbname='mart',user=role,password=passwords[role]) as db:
            rows=lambda q: db.execute(q).fetchall()
            if role=='duty':
                log=rows("""SELECT run_id,to_char(finished_at AT TIME ZONE 'Asia/Yekaterinburg','DD.MM.YYYY HH24:MI:SS'),
                    actor::text,status,coalesce(detail,'—'),round(1000*extract(epoch from finished_at-snapshot_at))
                    FROM etl_log ORDER BY run_id DESC LIMIT 50""")
                age=rows("SELECT round(extract(epoch from now()-max(snapshot_at))/60,1) FROM etl_log WHERE status='ok'")[0][0]
                return dict(log=log,age=age)
            deals=rows("""SELECT deal_id,branch_id,manager_id,paid,delivered,net
                           FROM fact_deal ORDER BY deal_id""")
            branches=rows("SELECT branch_id,branch FROM dim_branch ORDER BY branch_id")
            leads=rows("""SELECT origin_id,channel,opened,EXISTS(SELECT FROM fact_sale s
                WHERE s.lead_id=l.lead_id AND s.delivered BETWEEN l.opened AND l.opened+29)
                FROM fact_lead l""") if role=='director' else []
            items=orders.listing(store.connect,user)
            seen={i:(p,d,c) for i,p,d,c in rows('SELECT deal_id,paid,delivered,cancelled FROM fact_order')}
            for item in items:
                item['published']=seen.get(item['id'])==(item['paid'],item['delivered'],item['cancelled'])
            stock=orders.inventory.listing(store.connect,orders.scope(user))
            return dict(deals=deals,branches=branches,leads=leads,orders=items,today=orders.today(),stock=stock)

    @app.post('/api/demo/{action}')
    def demo(action:Literal['n','u','r','retry','error'],user=Depends(director)):
        with lock:
            changed=handover(action) if action in ('n','u','r') else None
            try:
                publish(inject=action=='error')
            except lab.s.pg.errors.ForeignKeyViolation:
                if action!='error': raise
                return dict(rollback=True,totals=totals())
            return dict(changed=changed,totals=totals(),rollback=False)

    @app.post('/api/stop')
    def stop(user=Depends(director)):
        server.should_exit=True
        return {'stopping':True}

    print('АвтоСеть ·',url,flush=True)
    if os.getenv('IAS_QUIET')!='1':
        def show():
            while not server.started and not server.should_exit: time.sleep(.15)
            if server.started: webbrowser.open(url)
        threading.Thread(target=show,daemon=True).start()
    server.run()

if __name__=='__main__':
    import requests
    with socket.socket() as sock:
        if sock.connect_ex((host,port))==0:
            with requests.Session() as session:
                session.trust_env=False
                if session.get(url+'/health',timeout=2).json().get('service')=='ias-salon-kt7':
                    webbrowser.open(url)
                    sys.exit()
            raise SystemExit('Порт занят. Задайте IAS_WEB_PORT.')
    print('Подготовка PostgreSQL, CRM, Sales и витрины...',flush=True)
    store=runtime.Store()
    lab.run(serve,store=store)

