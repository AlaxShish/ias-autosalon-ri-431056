"""Проверка ссылок, связности модели и границ доступа. Запуск python check_model.py."""
from pathlib import Path
import xml.etree.ElementTree as ET
src=Path(__file__).with_name('IAS.archimate')
d=ET.parse(src).getroot()
ids=[x.attrib['id'] for x in d.iter() if 'id' in x.attrib]
assert len(ids)==len(set(ids))
els={e.get('id'):e.get('name') for f in d.findall('folder') if f.get('type') not in ('relations','diagrams') for e in f.findall('element')}
edges={e.get('id'):e for e in d.find("folder[@type='relations']")}
graph={n:set() for n in els}
access=set()
for e in edges.values():
 a,b=e.get('source'),e.get('target')
 graph[a].add(b);graph[b].add(a)
 if e.get('{http://www.w3.org/2001/XMLSchema-instance}type').endswith(':AccessRelationship'):
  mode={'1':'чтение','0':'запись'}[e.get('accessType','0')]
  assert e.get('name')==mode
  access.add((els[a],mode,els[b]))
assert access=={('CRM','чтение','Обращения'),('Сервис продаж','чтение','Сделки и автомобили'),('Расчёт K1–K3','чтение','Витрина продаж')}|{(app,way,obj) for app,way in [('Загрузчик ИАС','запись'),('Grafana','чтение')] for obj in ['Витрина продаж','Журнал ETL']}
views=d.find("folder[@type='diagrams']")
seen=set()
for view in views:
 nodes={n.get('id'):n.get('archimateElement') for n in view.findall('child')}
 assert set(nodes.values())<=set(els)
 used=set()
 for line in view.findall('.//sourceConnection'):
  k=line.get('archimateRelationship');seen.add(k)
  for end in ('source','target'):
   used.add(line.get(end));assert nodes[line.get(end)]==edges[k].get(end)
 assert used==set(nodes),view.get('name')
assert seen==set(edges)
done=set();todo=[next(iter(els))]
while todo:
 n=todo.pop()
 if n not in done:done.add(n);todo.extend(graph[n]-done)
assert done==set(els),[els[n] for n in set(els)-done]
print(f'{len(els)} элементов, {len(edges)} отношений, {len(views)} представлений, {len(access)} связей доступа. Одна компонента связности. Ссылки согласованы.')
