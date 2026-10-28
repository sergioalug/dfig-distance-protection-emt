from pathlib import Path
import argparse,gzip,json,hashlib,shutil
import pandas as pd


def main():
    ap=argparse.ArgumentParser();ap.add_argument('--out',type=Path,required=True);ap.add_argument('parts',nargs='+',type=Path);a=ap.parse_args()
    manifests=[json.loads((p/'manifest.json').read_text()) for p in a.parts]
    if any(m['status']!='complete' for m in manifests):raise ValueError('Incomplete shard')
    if sorted(m['shard'] for m in manifests)!=list(range(len(manifests))):raise ValueError('Missing/duplicate shard')
    for m in manifests:
        if m['shards']!=len(manifests):raise ValueError('Wrong shard count')
        for key in ('source_sha256','configuration','relays','modes','limit'):
            if m[key]!=manifests[0][key]:raise ValueError('Different '+key)
    a.out.mkdir(parents=True,exist_ok=False)
    header=None
    with gzip.open(a.out/'elements.csv.gz','wt',encoding='utf-8',newline='') as dest:
        for p in a.parts:
            h=hashlib.sha256((p/'elements.csv.gz').read_bytes()).hexdigest()
            m=json.loads((p/'manifest.json').read_text())
            if h!=m['output_sha256']:raise ValueError('Changed shard')
            with gzip.open(p/'elements.csv.gz','rt',encoding='utf-8',newline='') as source:
                first=source.readline()
                if header is None:header=first;dest.write(header)
                elif first!=header:raise ValueError('Different headers')
                shutil.copyfileobj(source,dest)
    H=pd.concat([pd.read_csv(p/'input_fingerprints.csv') for p in a.parts])
    data=H[~H.archivo.str.endswith(('case_index.csv', 'indice_matriz.csv'))]
    if data.duplicated(['red','archivo']).any():raise ValueError('Duplicate signal input')
    H.drop_duplicates().to_csv(a.out/'input_fingerprints.csv',index=False)
    shutil.copytree(a.parts[0]/'codigo',a.out/'codigo')
    combined=manifests[0].copy();combined.pop('shard');combined.pop('shards')
    counts=data.groupby('red').size().to_dict()
    expected={k:sum(m['cases'].get(k,0) for m in manifests) for k in counts}
    if counts!=expected:raise ValueError('Wrong case counts')
    combined.update(status='complete',parts=[str(p) for p in a.parts],cases=counts,rows=sum(m['rows'] for m in manifests),
        seconds=sum(m['seconds'] for m in manifests),seconds_definition='sum of worker elapsed times; not wall time',
        output_sha256=hashlib.sha256((a.out/'elements.csv.gz').read_bytes()).hexdigest())
    (a.out/'manifest.json').write_text(json.dumps(combined,indent=2),encoding='utf-8')
    print(counts,combined['rows'])


if __name__=='__main__':main()
