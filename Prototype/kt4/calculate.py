from pathlib import Path
import json,csv,statistics
root=Path(__file__).resolve().parent
d=json.loads((root/'baseline.json').read_text(encoding='utf8'))
def save(name,rows):
    with (root/name).open('w',encoding='utf-8-sig',newline='') as f:
        csv.writer(f,delimiter=';').writerows([[str(x).replace('.',',') if isinstance(x,float) else x for x in r] for r in rows])
    for r in rows: print(*r)
payload=sum(map(sum,d['page_bytes'].values()))
storage=sum(sum(d[n+'_bytes'].values()) for n in ('crm','sales','mart'))
duration=statistics.median(d['load_seconds'])
rows=[['Множитель','Обращения','Сделки','Запросы','JSON, МиБ','Базы, МиБ','Базы с резервом и копией, МиБ','Время, с','Строк/с за 15 минут']]
for m in (1,10,100,1000,1500):
    rows.append([m,600*m,300*m,9*m+3,round(payload*m/2**20,3),round(storage*m/2**20,3),round(2.6*storage*m/2**20,3),round(duration*m,4),m])
save('capacity.csv',rows)
weights=[35,30,20,15]
rows=[['ADR','Вариант','Корректность 35','Устойчивость 30','Простота 20','Рост 15','Итог из 5']]
for n,label,score in [(1,'Агрегации в источниках',[3,2,5,2]),(1,'PostgreSQL mart',[5,4,4,4]),(1,'ClickHouse',[5,4,2,5]),(2,'Прямые связи',[2,2,4,2]),(2,'Узел ETL',[5,4,4,4]),(2,'Шина сообщений',[4,5,1,5]),(3,'Частичная публикация',[1,2,5,3]),(3,'Полный пакет с откатом',[5,5,4,2]),(3,'Инкремент без меток изменений',[2,3,2,5])]:
    rows.append([n,label,*score,round(sum(x*y for x,y in zip(weights,score))/100,2)])
save('matrix.csv',rows)
