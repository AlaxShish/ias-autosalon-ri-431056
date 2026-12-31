"""Постоянный локальный стенд. Тестовые кластеры остаются изолированными."""
from pathlib import Path
import contextlib, json, os, secrets, shutil, socket, subprocess, sys, time
import requests
import test_kt5 as lab
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parent/'kt6'))
from dashboards import build, ds
ROLES=('director','duty','salon_1','salon_2','salon_3')
state=Path(os.environ.get('IAS_HOME',Path(os.environ.get('LOCALAPPDATA',Path.home()))/'IAS-Salon')).resolve()
state.mkdir(mode=0o700,parents=True,exist_ok=True)
gfport=int(os.getenv('IAS_GF_PORT','3316'))
pgport=int(os.getenv('IAS_PG_PORT','55487'))
def save(path,obj):
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(obj,ensure_ascii=False),encoding='utf8')
    tmp.replace(path)

class Store:
    def __init__(self):
        cfg=state/'private.json'
        if not cfg.exists():
            if (state/'pg').exists():raise RuntimeError('Отсутствует private.json. Восстановите файл из копии.')
            token=secrets.token_urlsafe
            save(cfg,dict(admin=token(30),grafana_key=token(36),postgres=token(30),pgport=pgport,
                accounts={u:token(15) for u in ROLES},
                db={u:token(30) for u in (*ROLES,'loader','crm_reader','sales_reader')}))
        self.keys=json.loads(cfg.read_text(encoding='utf8'))
        if self.keys['pgport']!=pgport:raise RuntimeError('Укажите прежний IAS_PG_PORT')
        creds=state/'Accounts.txt'
        if not creds.exists():
            with creds.open('x',encoding='utf-8-sig') as f:
                print('Первичные пароли сайта и Grafana. Не публикуйте. После смены пароля старый больше не действует.',file=f)
                for u,v in self.keys['accounts'].items():print(u,v,sep='    ',file=f)
        print('Учётные записи:',creds,flush=True)

    @contextlib.contextmanager
    def cluster(self):
        folder=state/'pg'
        base=here.parents[2]/'pgsql/bin'
        exe=Path(os.environ.get('PGBIN',base if base.exists() else Path(shutil.which('initdb') or '.').parent))
        def call(name,*args):
            subprocess.run([exe/(name+('.exe' if os.name=='nt' else '')),'-D',folder,*args],check=True,stdout=subprocess.DEVNULL)
        if not (folder/'PG_VERSION').exists():
            key=state/'init.pass'
            key.write_text(self.keys['postgres'],encoding='ascii')
            try:call('initdb','-U','ias','-A','scram-sha-256','--pwfile',key,'--no-locale','-E','UTF8')
            finally:key.unlink(missing_ok=True)
        def connect(name):
            return lab.s.pg.connect(host='127.0.0.1',port=pgport,dbname=name,user='ias',password=self.keys['postgres'],autocommit=True)
        with socket.socket() as sock: live=sock.connect_ex(('127.0.0.1',pgport))==0
        if not live:call('pg_ctl','-l',state/'postgres.log','-o',f'-h 127.0.0.1 -p {pgport}','-w','start')
        with connect('postgres') as db:
            if Path(db.execute('SHOW data_directory').fetchone()[0]).resolve()!=folder.resolve():raise RuntimeError('Другой кластер')
        try:
            self.fresh=not (state/'ready').exists()
            if self.fresh:
                with connect('postgres') as admin:
                    for n in ('crm','sales','mart'):
                        if not admin.execute('SELECT 1 FROM pg_database WHERE datname=%s',(n,)).fetchone():
                            admin.execute('CREATE DATABASE '+n)
                        with connect(n) as db:
                            if not db.execute("SELECT 1 FROM pg_tables WHERE schemaname='public'").fetchone():
                                db.execute((here.parent/'kt3'/(n+'.sql')).read_text(encoding='utf8'))
            yield connect
        finally:call('pg_ctl','-m','fast','-w','stop')

    def initialize(self,connect,publish):
        saved=state/'director.json'
        if saved.exists():
            first=next(d for d in json.loads(saved.read_text(encoding='utf-8-sig'))['deals'] if d[0]==1)
            with connect('sales') as db:
                db.execute('UPDATE deal SET paid=%s, delivered=%s WHERE deal_id=1',(first[3],first[4]))
        publish()
        old=state/'duty.json'
        if old.exists():
            with connect('mart') as db,db.transaction():
                for i,finished,actor,status,detail,ms in reversed(json.loads(old.read_text(encoding='utf-8-sig'))['log']):
                    db.execute("""INSERT INTO etl_log(snapshot_at,finished_at,actor,status,detail)
                       SELECT t-%s*interval '1 ms',t,%s,%s,%s FROM
                       (SELECT to_timestamp(%s,'DD.MM.YYYY HH24:MI:SS')::timestamp AT TIME ZONE 'Asia/Yekaterinburg' t) z""",
                       (ms,actor,status,None if detail=='—' else detail,finished))
        (state/'ready').touch()

    def change(self,connect,action):
        with connect('sales') as db:
            dates={'u':('2026-09-02',None),'n':('2026-09-02','2026-09-03'),'r':(None,None)}
            if action=='u':
                return db.execute('UPDATE deal SET delivered=NULL WHERE deal_id=1 AND delivered IS NOT NULL').rowcount
            return db.execute('UPDATE deal SET paid=%s, delivered=%s WHERE deal_id=1 AND (paid,delivered) IS DISTINCT FROM (%s::date,%s::date)',dates[action]*2).rowcount

@contextlib.contextmanager
def grafana(admin,passwords,keys):
    home=Path(os.environ.get('GRAFANA_HOME',here.parents[2]/'grafana')).resolve()
    exe=home/'bin'/('grafana.exe' if os.name=='nt' else 'grafana')
    with contextlib.ExitStack() as stack:
        data=state/'grafana'
        port=gfport
        url=f'http://127.0.0.1:{port}'
        rootpass=keys['admin']
        with socket.socket() as sock:
            if sock.connect_ex(('127.0.0.1',port))==0:raise RuntimeError('Порт Grafana занят')
        env=os.environ.copy()
        for k,v in dict(AUTH_LOGIN_COOKIE_NAME='ias_session',SERVER_HTTP_PORT=port,SERVER_HTTP_ADDR='127.0.0.1',
                SECURITY_ADMIN_PASSWORD=rootpass,SECURITY_SECRET_KEY=keys['grafana_key'],
                ANALYTICS_REPORTING_ENABLED='false',ANALYTICS_CHECK_FOR_UPDATES='false',ANALYTICS_CHECK_FOR_PLUGIN_UPDATES='false',
                PLUGINS_PREINSTALL_DISABLED='true',USERS_ALLOW_SIGN_UP='false',USERS_DEFAULT_LANGUAGE='ru-RU',
                PATHS_DATA=data,PATHS_LOGS=data/'logs',PATHS_PLUGINS=data/'plugins',PATHS_PROVISIONING=data/'provisioning',
                SERVER_DOMAIN='127.0.0.1',SERVER_ROOT_URL=url+'/',SECURITY_COOKIE_SAMESITE='strict',DATABASE_WAL='true',LOG_MODE='console',LOG_LEVEL='warn').items():env['GF_'+k]=str(v)
        for sub in ['logs','plugins','provisioning']:(data/sub).mkdir(parents=True,exist_ok=True)
        for sub in ['datasources','plugins','dashboards','alerting','access-control']:(data/'provisioning'/sub).mkdir(parents=True,exist_ok=True)
        log=stack.enter_context((data/'grafana.log').open('a',encoding='utf8'))
        proc=subprocess.Popen([exe,'server','--homepath',home],cwd=home,env=env,stdout=log,stderr=subprocess.STDOUT)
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
        orgs={x['name']:x['id'] for x in call('orgs')}
        users={x['login']:x['id'] for x in call('users')}
        for idx,user in enumerate(ROLES):
            org=1 if idx==0 else orgs.get('IAS '+user) or call('orgs',{'name':'IAS '+user})['orgId']
            pwd=keys['accounts'][user]
            uid=users.get(user) or call('admin/users',dict(name=user,email=user+'@example.invalid',login=user,password=pwd,OrgId=org))['id']
            if org!=1:
                found=call(f'orgs/{org}/users')
                if not any(row['userId']==uid for row in found):
                    call(f'orgs/{org}/users',{'loginOrEmail':user,'role':'Viewer'})
                if any(row['userId']==uid for row in call('orgs/1/users')):
                    call(f'orgs/1/users/{uid}',method='DELETE')
                call(f'users/{uid}/using/{org}',{})
            if not any(d['uid']==ds['uid'] for d in call('datasources',org=org)):
                call('datasources',dict(name='IAS',uid=ds['uid'],type=ds['type'],access='proxy',url='127.0.0.1:'+str(admin.info.port),user=user,
                 database='mart',isDefault=True,jsonData={'database':'mart','sslmode':'disable','postgresVersion':1700,'maxOpenConns':4},
                 secureJsonData={'password':passwords[user]}),org)
            model=build(user,orders=True)
            model['refresh']='10s'
            existing=call('search?type=dash-db',org=org)
            if not any(d.get('uid')==model['uid'] for d in existing):
                call('dashboards/db',{'dashboard':model,'overwrite':False},org)
            elif user!='duty':
                previous=call('dashboards/uid/'+model['uid'],org=org)['dashboard']
                def has(panel,table):
                    return any(table in t.get('rawSql','') for t in panel.get('targets',[]))
                panels=previous['panels']
                if not any(has(p,'FROM stock JOIN') for p in panels):
                    if not any(has(p,'fact_order') for p in panels):
                        previous['time']=model['time']
                        previous['refresh']='10s'
                        for panel in panels:
                            for target in panel.get('targets',[]):
                                target['rawSql']=target.get('rawSql','').replace("::timestamptz AT TIME ZONE 'UTC'", "::timestamptz AT TIME ZONE 'Asia/Yekaterinburg'")
                        panels.append(model['panels'][-2])
                    else:
                        for panel in panels:
                            if has(panel,'fact_order'):panel['targets']=model['panels'][-2]['targets']
                    new=model['panels'][-1]
                    new['id']=max(p['id'] for p in panels)+1
                    new['gridPos']['y']=max(p['gridPos']['y']+p['gridPos']['h'] for p in panels)
                    panels.append(new)
                    call('dashboards/db',{'dashboard':previous,'overwrite':True},org)
            profiles[user]=dict(id=uid,org=org,path='/d/'+model['uid']+'/ias?orgId='+str(org))

            groups=call(f'users/{uid}/orgs')
            if len(groups)!=1 or groups[0]['orgId']!=org or groups[0]['role']!='Viewer':
                raise RuntimeError('Grafana: неправильная роль '+user)
        yield url, profiles

