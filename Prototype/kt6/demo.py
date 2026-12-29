from pathlib import Path
import os,sys,subprocess,tempfile,time,socket,secrets,json,webbrowser,contextlib
here=Path(__file__).resolve().parent
sys.path[:0]=[str(here),str(here.parent/'kt5')]
sys.dont_write_bytecode=True
import test_kt5 as lab
import requests
from dashboards import build,ds

def demo(admin,passwords,publish,totals,handover):
    container=os.getenv('IAS_CONTAINER')=='1'
    home=Path(os.environ.get('GRAFANA_HOME',here.parents[2]/'grafana')).resolve()
    exe=home/'bin'/('grafana.exe' if os.name=='nt' else 'grafana')
    with tempfile.TemporaryDirectory(prefix='ias_gf_',ignore_cleanup_errors=True) as tmp,contextlib.ExitStack() as stack:
        data=Path(tmp)
        port=3316 if container else 0
        if not port:
            with socket.socket() as sock:
                sock.bind(('127.0.0.1',0))
                port=sock.getsockname()[1]
        url=f'http://127.0.0.1:{port}'
        rootpass=os.environ['IAS_GF_PASSWORD'] if container else secrets.token_urlsafe(27)
        env=os.environ.copy()
        for k,v in dict(SERVER_HTTP_PORT=port,SERVER_HTTP_ADDR='0.0.0.0' if container else '127.0.0.1',
                SECURITY_ADMIN_PASSWORD=rootpass,SECURITY_SECRET_KEY=secrets.token_urlsafe(35),
                ANALYTICS_REPORTING_ENABLED='false',ANALYTICS_CHECK_FOR_UPDATES='false',ANALYTICS_CHECK_FOR_PLUGIN_UPDATES='false',
                PLUGINS_PREINSTALL_DISABLED='true',USERS_ALLOW_SIGN_UP='false',USERS_DEFAULT_LANGUAGE='ru-RU',
                PATHS_DATA=data,PATHS_LOGS=data/'logs',PATHS_PLUGINS=data/'plugins',PATHS_PROVISIONING=data/'provisioning',
                DATABASE_WAL='true',LOG_MODE='console',LOG_LEVEL='warn').items():env['GF_'+k]=str(v)
        for sub in ['logs','plugins','provisioning']:(data/sub).mkdir()
        for sub in ['datasources','plugins','dashboards','alerting','access-control']:(data/'provisioning'/sub).mkdir()
        log=stack.enter_context((data/'grafana.log').open('w',encoding='utf8'))
        proc=None if container else subprocess.Popen([exe,'server','--homepath',home],cwd=home,env=env,stdout=log,stderr=subprocess.STDOUT)
        def stop():
            if proc and proc.poll() is None:
                proc.terminate()
                try:proc.wait(8)
                except subprocess.TimeoutExpired:proc.kill();proc.wait()
        stack.callback(stop)
        http=stack.enter_context(requests.Session());http.trust_env=False
        def call(path,payload=None,org=1,auth=None,method=None):
            resp=http.request(method or ('POST' if payload!=None else 'GET'),url+'/api/'+path,auth=auth or ('admin',rootpass),
                headers={'X-Grafana-Org-Id':str(org)},json=payload,timeout=30)
            if not resp.ok:raise RuntimeError((path,resp.status_code,resp.text[:230]))
            return resp.json()
        print('Идёт подготовка Grafana. Первый запуск может занять несколько минут.',flush=True)
        for _ in range(360):
            try:
                if http.get(url+'/api/health',timeout=2).ok:break
            except requests.RequestException:pass
            if proc and proc.poll()!=None:break
            time.sleep(.5)
        if proc and proc.poll()!=None:
            raise RuntimeError((data/'grafana.log').read_text(encoding='utf8',errors='replace')[-1000:])
        print('Grafana',call('health')['version'],flush=True)
        profiles={}
        for idx,user in enumerate(['director','duty','salon_1','salon_2','salon_3']):
            org=1 if idx==0 else call('orgs',{'name':'IAS '+user})['orgId']
            pwd=secrets.token_urlsafe(12)
            uid=call('admin/users',dict(name=user,email=user+'@example.invalid',login=user,password=pwd,OrgId=org))['id']
            if org!=1:
                found=call(f'orgs/{org}/users')
                if not any(row['userId']==uid for row in found):
                    call(f'orgs/{org}/users',{'loginOrEmail':user,'role':'Viewer'})
                if any(row['userId']==uid for row in call('orgs/1/users')):
                    call(f'orgs/1/users/{uid}',method='DELETE')
                call(f'users/{uid}/using/{org}',{})
            call('datasources',dict(name='IAS',uid=ds['uid'],type=ds['type'],access='proxy',url='127.0.0.1:'+str(admin.info.port),user=user,
                 database='mart',isDefault=True,jsonData={'database':'mart','sslmode':'disable','postgresVersion':1700,'maxOpenConns':4},
                 secureJsonData={'password':passwords[user]}),org)
            model=build(user)
            result=call('dashboards/db',{'dashboard':model,'overwrite':True},org)
            profile=(user,pwd)
            memberships=call('user/orgs',org=org,auth=profile)
            if len(memberships)!=1 or memberships[0]['orgId']!=org or memberships[0]['role']!='Viewer':raise RuntimeError('Viewer scope '+user)
            q='SELECT count(*) FROM etl_log' if user=='duty' else 'SELECT count(*) FROM fact_sale'
            query={'queries':[{'refId':'A','datasource':ds,'format':'table','rawSql':q}],'from':'0','to':'2000000000000'}
            res=call('ds/query',query,org,profile)['results']['A']
            value=res['frames'][0]['data']['values'][0][0]
            print(user,value,flush=True)
            if int(value)!=[206,4,67,69,70][idx]:raise RuntimeError('Unexpected role totals')
            profiles[user]=[url+result['url'],pwd,org]
        if os.getenv('IAS_SMOKE')=='1':
            def scalar(role,query_text):
                query['queries'][0]['rawSql']=query_text
                _,password,orgid=profiles[role]
                result=call('ds/query',query,orgid,(role,password))['results']['A']
                return result['frames'][0]['data']['values'][0][0]
            for i in [1,2,3]:
                foreign=scalar('salon_'+str(i),f'SELECT count(*) FROM fact_deal WHERE branch_id<>{i}')
                if int(foreign)!=0:raise AssertionError('RLS')
            print('CHECK RLS: foreign rows = 0 for each salon')
            north=scalar('salon_2','SELECT count(*) FROM fact_deal WHERE paid IS NOT NULL AND delivered IS NULL')
            won=scalar('director',"SELECT count(*) FROM fact_lead l WHERE origin_id=2 AND channel='Сайт' AND opened+29<=date '2026-11-30' AND EXISTS (SELECT FROM fact_sale s WHERE s.lead_id=l.lead_id AND s.delivered BETWEEN l.opened AND l.opened+29)")
            leads=scalar('director',"SELECT count(*) FROM fact_lead WHERE origin_id=2 AND channel='Сайт' AND opened+29<=date '2026-11-30'")
            if [int(north),int(won),int(leads)]!=[11,24,58]:raise AssertionError('North')
            print('CHECK North pending 11, website 24/58')
            for action,expected in [('n',207),('n',207),('e',207),('retry',207),('u',206),('u',206),('r',206)]:
                if action in ('n','u','r'):handover(action)
                age_sql="SELECT max(snapshot_at)::text FROM etl_log WHERE status='ok'"
                before=scalar('duty',age_sql)
                try:publish(inject=action=='e')
                except lab.s.pg.errors.ForeignKeyViolation:
                    if action!='e':raise
                else:
                    if action=='e':raise AssertionError('missing rollback')
                if (before==scalar('duty',age_sql))!=(action=='e'):raise AssertionError('last success')
                q='SELECT count(*),sum(net),(SELECT count(*) FROM fact_deal WHERE paid IS NOT NULL AND delivered IS NULL) FROM fact_sale'
                query['queries'][0]['rawSql']=q
                frame=call('ds/query',query,1,('director',profiles['director'][1]))['results']['A']['frames'][0]
                row=[int(v[0]) for v in frame['data']['values']]
                query['queries'][0]['rawSql']='SELECT status FROM etl_log ORDER BY run_id DESC LIMIT 1'
                status=call('ds/query',query,profiles['duty'][2],('duty',profiles['duty'][1]))['results']['A']['frames'][0]['data']['values'][0][0]
                if row!=[expected,368223000 if expected==207 else 366723000,35 if action=='u' else 34] or status!=('error' if action=='e' else 'ok'):
                    raise AssertionError((action,row,status))
                print('CHECK',action,*row,status,flush=True)
            print('IAS_SMOKE_PASS',flush=True)
            return
        print('Локальные учётные записи действуют до закрытия стенда.')
        for user,(link,pwd,org) in profiles.items():print(user,pwd,link,flush=True)
        if not container and sys.stdin.isatty():webbrowser.open(profiles['director'][0])
        while True:
            try:cmd=input('n — выдать, u — снять выдачу, r — исходная сделка, Enter — обновить, e — ошибка, q — выход: ').strip().lower()
            except EOFError:
                if not container:break
                time.sleep(3600);continue
            if cmd=='q':break
            if cmd in ('n','u','r'):print('Изменено сделок:',handover(cmd))
            try:publish(inject=cmd=='e')
            except lab.s.pg.errors.ForeignKeyViolation:print('Пакет отклонён. Предыдущий отчёт сохранён.')
            print('Выдачи и сумма',totals())
if __name__=='__main__':lab.run(demo)

