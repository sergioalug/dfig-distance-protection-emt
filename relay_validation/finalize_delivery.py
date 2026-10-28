from pathlib import Path
import json,hashlib,shutil

root=Path(r'D:\Dataset\auditoria_z3_2026-10-14\reprocesado_integral_v1')
manifest=json.loads((root/'manifiesto.json').read_text())
checks=json.loads((root/'comprobacion.json').read_text())
assert manifest['status']=='complete'
assert sum(manifest['cases'].values())==7006
assert checks['missing_old']==0 and checks['outside_rounding']==0
post={}
for p in Path(__file__).parent.glob('*.py'):
    post[p.name]=hashlib.sha256(p.read_bytes()).hexdigest()
    target=root/'codigo'/p.name
    if target.exists():
        assert target.read_bytes()==p.read_bytes(),f'Source drift: {p}'
    else:shutil.copyfile(p,target)
manifest['postprocessing_sha256']=post
manifest['verification']=checks
manifest['deliverables_sha256']={name:hashlib.sha256((root/name).read_bytes()).hexdigest() for name in
    ['RESULTADOS.md','Revision_Z3_instrumentada.ipynb','comparacion_z3.csv','seguridad_z3_por_ventana.csv','comprobacion.json']}
(root/'manifiesto.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
print('Verified delivery: 7006 cases, full parity within rounding, code and artifacts registered.')
