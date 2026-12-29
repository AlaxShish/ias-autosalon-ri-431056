from pathlib import Path
import json,csv,copy
import jsonschema
folder=Path(__file__).resolve().parent
spec=json.loads((folder.parent/'Prototype/kt6/sales.openapi.json').read_text(encoding='utf8'))
schema=json.loads((folder/'Deal.schema.json').read_text())
assert spec['components']['schemas']['Deal']['required']==schema['required']
v=jsonschema.Draft202012Validator(schema,format_checker=jsonschema.FormatChecker())
rows=lambda name:list(csv.DictReader((folder/'Data'/('sales_'+name+'.csv')).open(encoding='utf-8-sig'),delimiter=';'))
b={r['branch_id']:r['branch'] for r in rows('branch')}
m={r['manager_id']:r['manager'] for r in rows('manager')}
vehicles={r['vehicle_id']:r for r in rows('vehicle')}
sample=[]
for r in rows('deal'):
 x=vehicles[r['vehicle_id']]
 obj={k:int(a) if k not in ('paid','delivered') else a or None for k,a in r.items()}
 obj.update(branch=b[r['branch_id']],manager=m[r['manager_id']],model=x['model'],used=x['used']=='True')
 v.validate(obj)
 sample.append(obj)
bad=copy.deepcopy(sample[0]);bad.pop('lead_id')
assert not v.is_valid(bad)
bad2=dict(sample[0],price=-1)
assert not v.is_valid(bad2)
print(len(sample),[e.message for r in [bad,bad2] for e in v.iter_errors(r)])


