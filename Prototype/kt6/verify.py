"""Проверка итоговых контрактов, запросов Grafana и исправления сделки № 1."""
import json,sys
from decimal import Decimal
from pathlib import Path
sys.dont_write_bytecode=True
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parent/'kt5'))
sys.path.insert(0,str(here))
from dashboards import build
import test_kt5 as lab

def verify(admin,passwords,publish,totals,handover):
    queries=[p['targets'][0]['rawSql'] for p in build('director')['panels']]
    def query(i,end='2026-11-30',branch='0',manager='0'):
        sql=queries[i].replace('$__timeFrom()',"'2026-09-01T00:00:00Z'").replace('$__timeTo()',"'"+end+"T23:59:59Z'")
        sql=sql.replace('${branch:sqlstring}',repr(branch)).replace('${manager:sqlstring}',repr(manager))
        return db.execute(sql).fetchall()
    results={}
    with lab.s.pg.connect(host='127.0.0.1',port=admin.info.port,dbname='mart',user='director',password=passwords['director'],autocommit=True) as db:
        def metrics(**opts):
            return [query(i,**opts)[0][0] for i in [0,1,2,3]]
        def record(key,row,expected):
            if row!=expected: raise AssertionError((key,row,expected))
            results[key]=row
            print(key,row)
        base=metrics()
        record('baseline',base,[206,366723000,Decimal('1780208.74'),34])
        assert str(base[2])=='1780208.74'
        sep=metrics(end='2026-09-30')
        expected=db.execute("select count(*),sum(net),round(avg(net),2) from fact_deal where delivered<='2026-09-30'").fetchone()
        pending=db.execute("select count(*) from fact_deal where paid<='2026-09-30' and (delivered is null or delivered>'2026-09-30')").fetchone()[0]
        record('september',sep,[*expected,pending])
        record('north',metrics(branch='2')[:2],[69,122989000])
        record('north_m2',metrics(branch='2',manager='2')[:2],[35,62457000])
        k5=query(7,branch='2')
        assert sorted(k5)==sorted(query(7,branch='2',manager='2'))
        assert any(row[0]=='Сайт' and row[1:3]==(58,24) for row in k5)
        results['north_K5']=k5
        for key,cmd,expected in [('delivery','n',[207,368223000,34]),('repeat','n',[207,368223000,34]),('correct','u',[206,366723000,35]),('repeat_correct','u',[206,366723000,35]),('reset','r',[206,366723000,34])]:
            handover(cmd)
            publish()
            row=metrics()
            record(key,[row[0],row[1],row[3]],expected)
            assert db.execute('select count(*),count(distinct deal_id) from fact_deal').fetchone()==(300,300)
        assert metrics()==base
    (Path(lab.s.os.getenv('IAS_RESULTS_DIR',here))/'verification.json').write_text(json.dumps(results,ensure_ascii=False,indent=2,default=str),encoding='utf8')

if __name__=='__main__':
    verify.export_contracts=True
    lab.run(verify)


