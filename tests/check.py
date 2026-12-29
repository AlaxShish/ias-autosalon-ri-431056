"""Проверка комплекта без работающего сервера и сторонних пакетов."""
import csv, json, zipfile, subprocess, sys
from pathlib import Path
base=Path(__file__).resolve().parents[1]
def data(table):
    with (base/'Materials/Data'/('mart_'+table+'.csv')).open(encoding='utf-8-sig') as f:
        return list(csv.DictReader(f,delimiter=';'))
for f in base.rglob('*'):
    if not f.is_file() or f.name.startswith("~$") or any(p.startswith('.') for p in f.relative_to(base).parts):continue
    if f.suffix=='.py':compile(f.read_bytes(),str(f),'exec')
    if f.suffix=='.json':json.loads(f.read_text(encoding='utf-8-sig'))
    if f.suffix in ('.pptx','.docx'):
        with zipfile.ZipFile(f) as z:assert z.testzip() is None
for name in ['IAS.pdf','Prototype/site/server.py','Defense/IAS.pptx','Prototype/kt6/director.json','Prototype/kt6/duty.json']:
    assert (base/name).stat().st_size>100
deals=data('fact_deal')
sales=[r for r in deals if r['delivered']]
assert len(data('fact_lead'))==600 and len(deals)==300
assert len(sales)==206 and sum(int(d['net']) for d in sales)==366723000
assert len([d for d in deals if d['paid'] and not d['delivered']])==34
subprocess.run([sys.executable,base/'Materials/Architecture/check_model.py'],check=True)
print('IAS_FILES_PASS')
