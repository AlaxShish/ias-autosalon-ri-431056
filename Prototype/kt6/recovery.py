"""Испытание D3. Только изолированные кластеры с искусственными данными."""
from pathlib import Path
import sys, os, subprocess, shutil, tempfile, time, json, hashlib, secrets
from datetime import datetime,timezone
sys.dont_write_bytecode=True
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parent/'kt5'))
cwd=Path.cwd()
import test_kt5 as lab
from psycopg import sql
s=lab.s
bin_dir=Path(os.environ.get('PGBIN',str(Path('../../../pgsql/bin').resolve() if Path('../../../pgsql/bin').exists() else Path(shutil.which('pg_dump') or '.').parent)))
dbs=['crm','sales','mart']
roles=['crm_reader','sales_reader','director','loader','duty','salon_1','salon_2','salon_3']
def tool(name,conn,*args):
    exe=bin_dir/(name+('.exe' if os.name=='nt' else ''))
    subprocess.run([exe,'-h','127.0.0.1','-U','ias','-p',str(conn.info.port),'-w',*args],
                   env=dict(os.environ,PGPASSWORD=conn.info.password),check=True)

def inventory(connect):
    data={}
    for db in dbs:
        with connect(db) as c:
            c.execute("SET TIME ZONE 'UTC'")
            tables=c.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY 1").fetchall()
            for (name,) in tables:
                rows=c.execute(sql.SQL("SELECT to_jsonb(t)::text FROM {} t ORDER BY to_jsonb(t)::text COLLATE \"C\"").format(sql.Identifier(name))).fetchall()
                data[db+'.'+name]=[len(rows),hashlib.sha256(json.dumps(rows,ensure_ascii=False).encode()).hexdigest()]
    return data

def check_access(connect,passwords):
    def as_role(role,query,db='mart'):
        with connect('postgres') as ctl:
            with s.pg.connect(host='127.0.0.1',port=ctl.info.port,user=role,password=passwords[role],dbname=db) as c:
                return c.execute(query).fetchall()
    for db,n in [('crm',600),('sales',300)]:
        assert as_role(db+'_reader','SELECT count(*) FROM api',db)==[(n,)]
    for i,n in enumerate([67,69,70],1):
        assert as_role('salon_'+str(i),'SELECT branch_id,count(*) FROM fact_sale GROUP BY 1')==[(i,n)]
    assert as_role('director','SELECT count(*),sum(net) FROM fact_sale')==[(206,366723000)]
    assert as_role('duty','SELECT count(*) FROM etl_log')==[(4,)]
    for role,table in [('duty','fact_deal'),('director','etl_log'),('loader','fact_sale')]:
        try:as_role(role,'SELECT 1 FROM '+table)
        except s.pg.errors.InsufficientPrivilege:pass
        else:raise AssertionError(role)
    with connect('mart') as c:
        assert c.execute("SELECT count(*) FROM fact_deal WHERE paid IS NOT NULL AND delivered IS NULL").fetchone()==(34,)
        assert c.execute("SELECT count(*) FROM fact_lead").fetchone()==(600,)
        assert c.execute("SELECT count(*) FROM fact_deal").fetchone()==(300,)
        assert c.execute("SELECT count(*) FROM pg_policies WHERE schemaname='public'").fetchone()==(9,)
    print('RESTORE OK: 600 leads, 300 deals, 206 deliveries, 366723000 RUB, 34 pending, 9 policies')

def restore(folder,expected):
    start=time.monotonic()
    passwords={r:secrets.token_urlsafe(27) for r in roles}
    with s.cluster(bootstrap=False) as connect:
        with connect('postgres') as ctl:
            assert not ctl.execute("SELECT datname FROM pg_database WHERE datname IN ('crm','sales','mart')").fetchall()
            for role,key in passwords.items():
                ctl.execute(sql.SQL('CREATE ROLE {} LOGIN PASSWORD {}').format(sql.Identifier(role),sql.Literal(key)))
            for db in dbs:
                path=folder/(db+'.dump')
                if hashlib.sha256(path.read_bytes()).hexdigest()!=expected['files'][db]:raise ValueError(db)
                tool('pg_restore',ctl,'--exit-on-error','--create','-d','postgres',path)
        elapsed=time.monotonic()-start
        actual=inventory(connect)
        if actual!=expected['tables']:raise AssertionError('table contents')
        check_access(connect,passwords)
        print('All',len(actual),'tables match; restore seconds',round(elapsed,3))
        return round(elapsed,3)

def backup(admin,passwords,publish,totals,handover):
    def connect(db):
        return s.pg.connect(host='127.0.0.1',port=admin.info.port,user='ias',password=admin.info.password,dbname=db,autocommit=True)
    # Экспорт в паузе между публикациями. Все источники этого стенда неизменны.
    result=dict(utc=datetime.now(timezone.utc).isoformat(),postgres=admin.info.server_version,tables=inventory(connect),files={})
    start=time.monotonic()
    for db in dbs:
        f=folder/(db+'.dump')
        tool('pg_dump',admin,'--format=custom','--create','--file',f,db)
        result['files'][db]=hashlib.sha256(f.read_bytes()).hexdigest()
    result['backup_seconds']=round(time.monotonic()-start,3)
    result['checked']={'leads':600,'deals':300,'delivered':206,'revenue':366723000,'pending':34,'salons':[67,69,70],'policies':9,'log':4}
    return result

if __name__=='__main__':
    if not __debug__:raise RuntimeError('Assertions required')
    if len(sys.argv)==3 and sys.argv[1]=='--restore':
        folder=(cwd/sys.argv[2]).resolve()
        restore(folder,json.loads((folder/'manifest.json').read_text(encoding='utf8')))
    else:
        folder=(cwd/sys.argv[1]).resolve() if len(sys.argv)==2 else Path(tempfile.mkdtemp(prefix='ias_dr_'))
        folder.mkdir(parents=True,exist_ok=True)
        if any(folder.iterdir()):raise ValueError('Specify an empty directory')
        result=lab.run(backup)
        # Исходный кластер уже остановлен и удалён.
        result['restore_seconds']=restore(folder,result)
        (folder/'manifest.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
        print(folder)
