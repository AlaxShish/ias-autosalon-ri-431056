"""Нагрузочная проба и интеграционные тесты на временном кластере PostgreSQL."""
import sys,contextlib,json,time,statistics
from pathlib import Path
out=Path(__file__).resolve().parent
sys.path.insert(0,str(out.parent/'kt3'))
sys.dont_write_bytecode=True
import stand as s
from fastapi.responses import JSONResponse

class Meter(s.Breaker):
    def __init__(self):
        super().__init__()
        self.lengths=[]
    def get(self,url,offset):
        batch=super().get(url,offset)
        self.lengths.append(len(json.dumps(batch,ensure_ascii=False,separators=(',',':')).encode()))
        return batch

def run():
    data={}
    with s.cluster() as connect,contextlib.ExitStack() as stack:
        crm=s.service(connect,'crm',s.Lead)
        sales=s.service(connect,'sales',s.Deal)
        @sales.get('/v2/branches',response_model=list[s.Branch])
        def branches(offset:int=s.Query(0,ge=0),limit:int=s.Query(100,ge=1,le=100)):
            with connect('sales') as conn,conn.cursor(row_factory=s.dict_row) as cur:
                return cur.execute('SELECT * FROM branch ORDER BY branch_id LIMIT %s OFFSET %s',(limit,offset)).fetchall()
        outage=False
        hits=[]
        @sales.middleware('http')
        async def fault(request,call_next):
            if outage:
                hits.append(time.monotonic())
                return JSONResponse({'detail':'test'},status_code=503)
            return await call_next(request)
        (out/'sales.openapi.json').write_text(json.dumps(sales.openapi(),ensure_ascii=False,indent=2),encoding='utf8')
        urls=[stack.enter_context(s.serve(app)) for app in [crm,sales]]
        db=stack.enter_context(connect('mart'))
        meters={m:Meter() for m in [s.Lead,s.Deal,s.Branch]}
        def reader(url,model):
            return s.read(url,model,meters[model])
        def load():
            start=time.perf_counter()
            s.publish(db,urls,reader=reader,with_directory=True)
            return round(time.perf_counter()-start,4)
        def totals():
            return db.execute('SELECT count(*),sum(net) FROM fact_sale').fetchone()
        times=[load()]
        data['page_bytes']={m.__name__:list(c.lengths) for m,c in meters.items()}
        for name in ['crm','sales','mart']:
            with connect(name) as conn:
                data[name+'_bytes']=dict(conn.execute("SELECT relname,pg_total_relation_size(oid) FROM pg_class WHERE relnamespace='public'::regnamespace AND relkind='r'").fetchall())
        times.extend(load() for _ in range(4))
        data['load_seconds']=times
        assert totals()==(206,366723000)
        q=Path('kpi.sql').read_text().split(';')[1]
        db.execute(q).fetchall()
        trials=[]
        for i in range(20):
            start=time.perf_counter()
            row=db.execute(q).fetchone()
            trials.append(round(1000*(time.perf_counter()-start),4))
            assert row==(34,)
        data['K4_ms']=trials
        data['p95_ms']=sorted(trials)[18]
        assert data['p95_ms']<=2000
        with connect('sales') as c:c.execute("INSERT INTO branch VALUES(4,'Запад')")
        with connect('crm') as c:c.execute('UPDATE lead SET origin_id=4 WHERE lead_id=1')
        try:s.publish(db,urls)
        except s.pg.errors.ForeignKeyViolation:pass
        else:raise AssertionError('Expected missing branch')
        assert totals()==(206,366723000)
        load()
        sample=db.execute("SELECT count(*),count(s.deal_id) FROM fact_lead l LEFT JOIN fact_sale s USING(lead_id) WHERE origin_id=4").fetchone()
        assert sample==(1,0)
        data['branch4_leads_sales']=sample
        print('Проверка 503 и паузы 30 с',flush=True)
        outage=True
        try:load()
        except s.requests.HTTPError:pass
        else:raise AssertionError('Expected HTTP 503')
        assert len(hits)==3
        try:load()
        except RuntimeError as err:assert '30' in str(err)
        else:raise AssertionError('Expected open breaker')
        assert len(hits)==3 and totals()==(206,366723000)
        time.sleep(max(0,meters[s.Deal].until-time.monotonic())+.05)
        outage=False
        load()
        assert totals()==(206,366723000) and meters[s.Deal].errors==0
        data['HTTP_503_count']=len(hits)
        data['seconds_since_last_503']=round(time.monotonic()-hits[-1],3)
        data['log']=db.execute('SELECT run_id,status,detail FROM etl_log ORDER BY 1').fetchall()
        data['total']=totals()
    report=json.dumps(data,indent=2,ensure_ascii=False)
    (out/'measurements.json').write_text(report,encoding='utf8')
    print(report)
if __name__=='__main__':run()
