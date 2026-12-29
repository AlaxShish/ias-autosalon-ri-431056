"""НФТ4. Публикация отчёта за вчера и проверка семи последовательных дат."""
from pathlib import Path
from datetime import datetime,date,timedelta,timezone
import json,sys,os,contextlib
from uuid import uuid4
root=Path(__file__).resolve().parent
cwd=Path.cwd()
sys.dont_write_bytecode=True
sys.path.insert(0,str(root.parent/'kt5'))
import test_kt5 as lab
local=timezone(timedelta(hours=5))
def now():return datetime.now(local)
def issue(connect,loader,urls,reader,director,duty,cutoff=None):
    # Отдельный неизменяемый учебный набор. Контрольная выдача приходится на последний день среза.
    end=cutoff or started.date()-timedelta(days=1)
    first=end-timedelta(days=90)
    offset=(first-date(2026,9,1)).days
    with connect('crm') as crm,connect('sales') as sales:
        crm.execute('UPDATE lead SET opened=opened+%s::int',(offset,))
        sales.execute('UPDATE deal SET paid=paid+%s::int, delivered=delivered+%s::int',(offset,offset))
        sales.execute('UPDATE deal SET paid=%s, delivered=%s WHERE deal_id=1',(end,end))
        reference=sales.execute('SELECT count(*),sum(price-discount),max(delivered) FROM deal WHERE delivered<=%s',(end,)).fetchone()
    lab.s.publish(loader,urls,reader=reader,with_directory=True,calendar_start=first)
    actual=director.execute('SELECT count(*),sum(net),max(delivered) FROM fact_sale').fetchone()
    rows=director.execute('SELECT branch_id,count(*),sum(net) FROM fact_sale GROUP BY 1 ORDER BY 1').fetchall()
    status,finished=duty.execute('SELECT status,finished_at FROM etl_log ORDER BY run_id DESC LIMIT 1').fetchone()
    if reference!=actual or actual!=(207,368223000,end) or status!='ok' or len(rows)!=3:
        raise RuntimeError('Source and report disagree')
    report={'start':first.isoformat(),'cutoff':end.isoformat(),'sales':actual[:2],'branches':rows,
            'etl_finished':finished.astimezone(local).isoformat(),'synthetic':True}
    if cutoff is not None:
        report['prepared_at']=now().isoformat()
        return report
    tmp=folder/(key+'.part')
    tmp.write_text(json.dumps(report,indent=2),encoding='utf8')
    tmp.replace(folder/(key+'.report.json'))
    timestamp=now()
    ok=timestamp.date()==started.date() and timestamp.hour<8
    return {'status':'on_time' if ok else 'late','published':timestamp.isoformat(),'cutoff':end.isoformat()}
def summarize(folder):
    days=set()
    for path in folder.glob('*.run.json'):
        row=json.loads(path.read_text(encoding='utf8'))
        if row.get('status')!='on_time':continue
        stamp=datetime.fromisoformat(row['published']).astimezone(local)
        if stamp.hour>=8 or row['cutoff']!=(stamp.date()-timedelta(days=1)).isoformat():continue
        report=json.loads(path.with_name(path.name.replace('.run.json','.report.json')).read_text(encoding='utf8'))
        if report['cutoff']==row['cutoff'] and report['sales']==[207,368223000]:days.add(stamp.date())
    streak=best=0
    for d in sorted(days):
        streak=streak+1 if d-timedelta(days=1) in days else 1
        best=max(streak,best)
    print(json.dumps({'on_time_days':sorted(map(str,days)),'longest_streak':best,'NFR4':best>=7}))
    return best>=7
if __name__=='__main__':
    folder=(cwd/sys.argv[1]).resolve() if len(sys.argv)>1 else root/'observations'
    if '--replay' in sys.argv:
        folder.mkdir(exist_ok=True,parents=True)
        started=now()
        def series(*args):
            trials=[]
            # Сдвиг задаётся относительно исходных дат, поэтому нужен чистый набор на каждом шаге.
            connect=args[0]
            for i in range(7,0,-1):
                if trials:
                    with connect('crm') as crm,connect('sales') as sales:
                        crm.execute("UPDATE lead SET opened=date '2026-09-01'+lead_id%60")
                        sales.execute("UPDATE deal SET paid=CASE WHEN lead_id%10<>0 THEN date '2026-09-02'+lead_id%60 END, delivered=CASE WHEN lead_id%10<>0 AND lead_id%14<>0 THEN date '2026-09-04'+lead_id%60 END")
                trials.append(issue(*args,cutoff=started.date()-timedelta(days=i)))
            return trials
        results=lab.run(daily=series)
        evidence=dict(mode='accelerated_replay',observed_mornings=0,NFR4=False,started=started.isoformat(),finished=now().isoformat(),trials=results)
        (folder/'replay.json').write_text(json.dumps(evidence,indent=2),encoding='utf8')
        print('REPLAY',len(results),results[0]['cutoff'],results[-1]['cutoff'])
        sys.exit()
    if '--summary' in sys.argv:
        summarize(folder)
        sys.exit()
    folder.mkdir(exist_ok=True,parents=True)
    started=now()
    key=started.strftime('%Y%m%d-%H%M%S-')+uuid4().hex[:8]
    row={'started':started.isoformat(),'status':'failed'}
    try:
        with (folder/(key+'.log')).open('w',encoding='utf8') as log,contextlib.redirect_stdout(log):
            row.update(lab.run(daily=issue))
    except Exception as exc:
        row['error']=type(exc).__name__
        raise
    finally:
        (folder/(key+'.run.json')).write_text(json.dumps(row,indent=2),encoding='utf8')
    print(row)
    summarize(folder)
