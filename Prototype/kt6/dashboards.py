from pathlib import Path
import json
out=Path(__file__).parent
ds={'type':'grafana-postgresql-datasource','uid':'iasmart'}
def build(role,orders=False):
    it=role=='duty'
    branch=role.startswith('salon')
    panels=[]
    variables=[]
    def add(title,q,x,y,w,h,kind='table',color='blue',unit='none',digits=0):
        defaults=dict(unit=unit,decimals=digits,color=dict(mode='fixed',fixedColor=color),noValue='—')
        opt={'showHeader':True,'cellHeight':'sm'}
        if kind=='stat':
            opt=dict(reduceOptions=dict(calcs=['lastNotNull'],fields='',values=False),colorMode='value',graphMode='none',textMode='value',justifyMode='center')
        elif kind=='timeseries':
            defaults['custom']=dict(drawStyle='bars',fillOpacity=80,lineWidth=1,showPoints='never')
            opt=dict(legend=dict(showLegend=False),tooltip=dict(mode='single'))
        else:
            defaults={'custom':{'align':'auto','cellOptions':{'type':'auto'}}}
        panels.append(dict(id=len(panels)+1,title=title,type=kind,datasource=ds,gridPos=dict(x=x,y=y,w=w,h=h),
            targets=[dict(refId='A',rawQuery=True,editorMode='code',format='time_series' if kind=='timeseries' else 'table',rawSql=q,datasource=ds)],
            options=opt,fieldConfig={'defaults':defaults,'overrides':[]}))
    if not it:
        def variable(name,title,sql):
            variables.append(dict(type='query',name=name,label=title,query=sql,definition=sql,datasource=ds,
                     refresh=1,multi=False,options=[],current={'text':'Все','value':'0'}))
        variable('branch','Филиал',"""SELECT 'Все' AS __text, '0' AS __value UNION ALL SELECT branch,branch_id::text FROM dim_branch""")
        variable('manager','Менеджер',"""SELECT 'Все' AS __text, '0' AS __value UNION ALL SELECT DISTINCT 'М'||manager_id,manager_id::text FROM fact_deal""")
        start="($__timeFrom()::timestamptz AT TIME ZONE 'UTC')::date"
        end="($__timeTo()::timestamptz AT TIME ZONE 'UTC')::date"
        if orders:
            start=start.replace('UTC','Asia/Yekaterinburg')
            end=end.replace('UTC','Asia/Yekaterinburg')
        bf="(${branch:sqlstring}='0' OR branch_id::text=${branch:sqlstring})"
        flt=bf+" AND (${manager:sqlstring}='0' OR manager_id::text=${manager:sqlstring})"
        where=f" WHERE delivered BETWEEN {start} AND {end} AND {flt}"
        for i,(title,expr,col) in enumerate([('Выдано, шт.','count(*)','light-blue'),('Продажи, ₽','coalesce(sum(net),0)','green'),('Средний чек, ₽','round(avg(net),2)','purple')]):
            add(title,'SELECT '+expr+' AS value FROM fact_sale'+where,6*i,0,6,4,'stat',col,'locale',2 if i==2 else 0)
        add('Ожидают выдачи на конец периода',f"SELECT count(*) AS value FROM fact_deal WHERE paid<={end} AND (delivered IS NULL OR delivered>{end}) AND {flt}",18,0,6,4,'stat','orange')
        add('Выдачи по неделям, шт.',"""SELECT greatest(date_trunc('week',delivered::timestamp) AT TIME ZONE 'UTC',$__timeFrom()::timestamptz) AS "time",count(*) AS "Выдачи" FROM fact_sale"""+where+' GROUP BY 1 ORDER BY 1',0,4,13,8,'timeseries','light-blue')
        add('Результаты по филиалам','''SELECT branch AS "Филиал",count(*) AS "Выдачи",sum(net) AS "Сумма, ₽",round(avg(net),2)::text AS "Чек, ₽" FROM fact_sale JOIN dim_branch USING(branch_id)'''+where+' GROUP BY 1 ORDER BY 3 DESC',13,4,11,8)
        add('Менеджеры по объёму продаж','''SELECT 'М'||manager_id AS "Менеджер",count(*) AS "Выдачи",sum(net) AS "Сумма, ₽" FROM fact_sale'''+where+' GROUP BY 1 ORDER BY 3 DESC',0,12,11,8)
        if not branch:
            add('Конверсия за 30 дней по месту обращения · все менеджеры',f"""SELECT channel AS "Канал",count(*) AS "Обращения", count(*) FILTER (WHERE won) AS "С выдачей",round(100*avg(won::int),2)::text AS "Доля, %" FROM
            (SELECT l.channel,EXISTS(SELECT FROM fact_sale s WHERE s.lead_id=l.lead_id AND s.delivered BETWEEN l.opened AND l.opened+29) AS won FROM fact_lead l WHERE opened>={start} AND opened+29<={end} AND {bf.replace('branch_id','origin_id')}) t GROUP BY 1 ORDER BY avg(won::int) DESC""",11,12,13,8)
        else:
            add('Очередь на выдачу',f"""SELECT deal_id AS "Сделка",paid::text AS "Оплата",'М'||manager_id AS "Менеджер" FROM fact_deal WHERE paid<={end} AND (delivered IS NULL OR delivered>{end}) AND {flt} ORDER BY paid""",11,12,13,8)
        if orders:
            add('Заказы с сайта · по дате оформления',f"""SELECT o.deal_id AS "Договор",created::text AS "Дата",
                branch AS "Филиал",s.plate AS "Номер",o.model AS "Автомобиль",net AS "Сумма, ₽",'М'||manager_id AS "Менеджер",
                CASE WHEN cancelled IS NOT NULL THEN 'Отменён' WHEN delivered IS NOT NULL THEN 'Выдан'
                  WHEN paid IS NOT NULL THEN 'Оплачен' ELSE 'Новый' END AS "Статус",
                paid::text AS "Оплата",delivered::text AS "Выдача",cancelled::text AS "Отмена"
                FROM fact_order o JOIN dim_branch USING(branch_id) JOIN (SELECT vehicle_id,plate FROM stock) s USING(vehicle_id)
                WHERE created BETWEEN {start} AND {end} AND {flt} ORDER BY o.deal_id DESC""",0,20,24,9)
            add('В наличии · свободные автомобили сейчас',f"""SELECT brand AS "Марка",model AS "Модель",
                plate AS "Номер",branch AS "Салон",CASE WHEN used THEN 'С пробегом' ELSE 'Новый' END AS "Состояние",
                price AS "Цена, ₽" FROM stock JOIN dim_branch USING(branch_id)
                WHERE status='available' AND {bf} ORDER BY branch,brand,model,plate""",0,29,24,10)
    else:
        scope=' FROM etl_log WHERE $__timeFilter(finished_at)'
        for i,(title,expr,color) in enumerate([('Последний статус',"CASE (array_agg(status ORDER BY run_id DESC))[1] WHEN 'ok' THEN 1 WHEN 'error' THEN 0 END",'light-blue'),('Минут с успешной загрузки',"round(extract(epoch from now()-max(snapshot_at) FILTER(WHERE status='ok'))/60,1)",'purple'),('Успешные запуски',"count(*) FILTER(WHERE status='ok')",'green'),('Ошибки',"count(*) FILTER(WHERE status='error')",'orange')]):
            add(title,'SELECT '+expr+' AS value'+scope,6*i,0,6,4,'stat',color,'none',1 if i==1 else 0)
        panels[0]['fieldConfig']['defaults']['mappings']=[{'type':'value','options':{'1':{'text':'Успешно','color':'green','index':0},'0':{'text':'Ошибка','color':'red','index':1}}}]
        add('Длительность попыток, мс','''SELECT run_id AS "Запуск",status AS "Статус",round(1000*extract(epoch from finished_at-snapshot_at)) AS "Время, мс"'''+scope+' ORDER BY run_id DESC',0,4,12,8)
        add('Причины отказов',"""SELECT detail AS "Тип ошибки",count(*) AS "Число" """+scope+" AND status='error' GROUP BY 1 ORDER BY 2 DESC",12,4,12,8)
        add('Журнал загрузок · время Екатеринбурга',"""SELECT run_id AS "Запуск",to_char(finished_at AT TIME ZONE 'Asia/Yekaterinburg','DD.MM.YYYY HH24:MI:SS') AS "Завершение",actor::text AS "Исполнитель",status AS "Статус",coalesce(detail,'—') AS "Ошибка" """+scope+' ORDER BY run_id DESC LIMIT 50',0,12,24,9)
    return dict(uid='ias-ops' if it else 'ias-sales',title='Контроль загрузок' if it else 'Продажи автосалонов',schemaVersion=39,version=1,editable=False,
        timezone='utc',refresh='10s' if it else '',time={'from':'now-6h','to':'now'} if it else {'from':'2026-09-01T00:00:00Z','to':'now' if orders else '2026-11-30T23:59:59Z'},
        tags=['ИАС','РИ-431056'],panels=panels,templating={'list':variables},annotations={'list':[]})
if __name__=='__main__':
    for role in ['director','salon_1','duty']:
        (out/(role+'.json')).write_text(json.dumps(build(role),ensure_ascii=False,indent=2),encoding='utf8')
