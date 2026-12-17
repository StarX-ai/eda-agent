"""npnp Pro API sources + STEP download -> official upgrade -> official Altium export.
Python 3.10+ standard library and Node.js 20+. Runtime assets stay in --work-dir.
"""
import argparse, datetime, hashlib, json, re, shutil, subprocess, sys, tarfile, urllib.request, urllib.error, urllib.parse, zipfile
from pathlib import Path
from collections import Counter

UI_URL='https://modules.lceda.cn/pro-ui/4.1.108.2c21afa3/js/ui.js'
ENGINE_URL='https://modules.lceda.cn/chameleon/4.1.73.d03a7ee3/chameleon-4.1.73.d03a7ee3.eext'
ACORN_URL='https://registry.npmjs.org/acorn/-/acorn-8.15.0.tgz'
HASHES={'ui.js':'fdc88fc964745370cb9d6517f164eee55ead51603d328fdd8194e02d6df33c93',
'convert-node-server.js':'68e42e008eae3acb40abbbc9fec476f2ac94e8405b970ee296299d7ca915d858',
'acorn.cjs':'fdb08546776ec6228b03e8d02b40d4ab3255bae5f401adba7ff5dad927ac5c9c'}
SEARCH='https://pro.lceda.cn/api/szlcsc/eda/product/list'
DETAIL='https://pro.lceda.cn/api/components/'
STEP='https://modules.lceda.cn/qAxj6KHrDKw4blvCG8QJPs7Y/'
GUID=rb'[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}'

def dump(p,value):
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')

def sha(b): return hashlib.sha256(b).hexdigest()

def safe(value):
    name=re.sub(r'[<>:"/\\|?*\x00-\x1f]','_',str(value)).rstrip(' .')
    if not name or name in ('.','..'): raise ValueError('Missing source title')
    if re.fullmatch(r'(?i)(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?',name): name='_'+name
    return name

def fetch(url,dest):
    dest.parent.mkdir(parents=True,exist_ok=True)
    try:
        req=urllib.request.Request(url,headers={'User-Agent':'npnp/1.0.2'})
        with urllib.request.urlopen(req,timeout=45) as res: data=res.read()
        dest.write_bytes(data)
        return data
    except urllib.error.HTTPError as e:
        dest.with_suffix(dest.suffix+'.http-error.bin').write_bytes(e.read())
        dump(dest.with_suffix(dest.suffix+'.error.json'),{'url':url,'status':e.code,'message':str(e)})
        raise RuntimeError(f'HTTP {e.code}: {url}; failure evidence saved') from e

def assets(cache):
    cache.mkdir(parents=True,exist_ok=True)
    ui,engine,acorn=(cache/n for n in HASHES)
    if not ui.exists(): fetch(UI_URL,ui)
    if not engine.exists():
        archive=cache/'chameleon.eext'
        if not archive.exists(): fetch(ENGINE_URL,archive)
        with zipfile.ZipFile(archive) as z:
            n=next(n for n in z.namelist() if n.endswith('js/convert-node-server.js'))
            engine.write_bytes(z.read(n))
    if not acorn.exists():
        archive=cache/'acorn.tgz'
        if not archive.exists(): fetch(ACORN_URL,archive)
        with tarfile.open(archive,'r:gz') as z: acorn.write_bytes(z.extractfile('package/dist/acorn.js').read())
    for p in [ui,engine,acorn]:
        if sha(p.read_bytes())!=HASHES[p.name]: raise ValueError(f'Pinned asset hash mismatch: {p}')
    return {p.name:str(p.resolve()) for p in [ui,engine,acorn]}

def sources(part,output,source_dir):
    root=output/'sources';root.mkdir()
    url=SEARCH+'?'+urllib.parse.urlencode({'wd':part})
    if source_dir:
        search=source_dir/'search-response.json'
        if not search.exists(): search=source_dir/'sources/search-response.json'
        source_dir=search.parent
        raw=search.read_bytes();(root/'search-response.json').write_bytes(raw)
    else: raw=fetch(url,root/'search-response.json')
    results=json.loads(raw).get('result')
    if not isinstance(results,list): raise ValueError('Invalid search result')
    exact=[x for x in results if str(x.get('product_code','')).upper()==part or str((x.get('attributes') or {}).get('Supplier Part','')).upper()==part]
    if not exact: raise ValueError(f'No exact match for {part}')
    item=exact[0];paths={}
    manifest={'part':part,'mode':'existing_raw_files' if source_dir else 'live_api','time':datetime.datetime.now().astimezone().isoformat(),
              'files':[{'url':url,'file':'sources/search-response.json','sha256':sha(raw)}]}
    candidates=[]
    if source_dir:
        for p in source_dir.rglob('*.json'):
            try:
                j=json.loads(p.read_bytes())
                if isinstance(j,dict) and isinstance(j.get('result'),dict): candidates.append((p,j['result']))
            except ValueError: pass
    for kind,attr,doctype in [('symbol','Symbol',2),('footprint','Footprint',4)]:
        uid=(item.get(kind) or {}).get('uuid') or (item.get('attributes') or {}).get(attr)
        if not uid: raise ValueError('Missing '+kind+' UUID')
        url=DETAIL+urllib.parse.quote(uid,safe='')+'?'+urllib.parse.urlencode({'uuid':uid})
        if source_dir:
            matches=[p for p,r in candidates if r.get('uuid')==uid]
            if not matches: raise ValueError('Source UUID missing: '+uid)
            raw=matches[0].read_bytes()
        else: raw=fetch(url,root/(kind+'-response.json'))
        r=json.loads(raw).get('result')
        if not isinstance(r,dict) or r.get('uuid')!=uid or int(r.get('docType',0))!=doctype: raise ValueError('Wrong '+kind+' response')
        if not isinstance(r.get('dataStr'),str) or not r['dataStr'].strip(): raise ValueError('Missing Pro row protocol')
        title=r.get('display_title') or r.get('title') or uid
        dest=root/kind/(safe(title)+'.json');dest.parent.mkdir(exist_ok=True);dest.write_bytes(raw)
        temp=root/(kind+'-response.json')
        if temp.exists(): temp.unlink()
        paths[kind]=str(dest.resolve())
        manifest['files'].append({'url':url,'uuid':uid,'title':r.get('title'),'display_title':r.get('display_title'),
                                 'file':dest.relative_to(output).as_posix(),'sha256':sha(raw)})
    dump(output/'source-manifest.json',manifest)
    return item,paths

def download_step(item,output,skip=False):
    report={'status':'skipped' if skip else 'missing','embedded_in_pcbdoc':False,
            'geometry_or_altium_gui_verified':False}
    if skip:
        report['reason']='Explicit --skip-3d option'
    else:
        attrs=item.get('attributes') or {}
        seed=attrs.get('3D Model')
        if not seed:
            report['reason']='Source device has no 3D Model UUID'
        else:
            report['seed_uuid']=seed
            root=output/'sources/model';root.mkdir(parents=True,exist_ok=True)
            url=DETAIL+urllib.parse.quote(seed,safe='')+'?'+urllib.parse.urlencode({'uuid':seed})
            report['detail_url']=url
            temporary=root/'step-response.bin'
            try:
                raw=fetch(url,root/'model-detail.json')
                detail=json.loads(raw);result=detail.get('result') or {}
                if not isinstance(result,dict): raise ValueError('Invalid model detail response')
                uid=(result.get('3d_model_uuid') if detail.get('code',0)==0 else None) or seed
                title=result.get('display_title') or attrs.get('3D Model Title') or result.get('title') or seed
                url=STEP+urllib.parse.quote(uid,safe='')
                report.update(model_uuid=uid,model_title=title,download_url=url,
                              detail_sha256=sha(raw))
                data=fetch(url,temporary)
                if not data.lstrip().startswith(b'ISO-10303-21;') or b'END-ISO-10303-21;' not in data:
                    raise ValueError('Response is not a complete STEP exchange file; original response retained')
                name=safe(title)
                if not name.lower().endswith(('.step','.stp')): name+='.step'
                destination=output/name
                destination.write_bytes(data);temporary.unlink()
                report.update(status='downloaded',file=name,bytes=len(data),sha256=sha(data),
                              source_mode='live_api',step_header_and_trailer_valid=True)
            except (RuntimeError,ValueError,OSError) as error:
                report.update(status='failed',reason=str(error))
    dump(output/'model-download.json',report)
    if report['status'] in ('failed','missing'):
        print('WARNING: STEP model '+report['status']+': '+report['reason'],flush=True)
    else: print('STEP model:',report.get('file',report['status']),flush=True)
    return report

def preflight_step(model, output, work, part):
    """Stage candidates outside the raw export. Leave the official conversion usable on failure."""
    import tempfile
    source = output/model['file']
    folder = Path(tempfile.mkdtemp(prefix=part+'-logo-', dir=work))
    review = folder/'review'
    try:
        cmd = [sys.executable, '-B', str(Path(__file__).with_name('step_logo.py')), str(source), str(review)]
        result = subprocess.run(cmd, capture_output=True, timeout=120)
        if result.returncode:
            raise RuntimeError(result.stderr.decode('utf-8','replace')[-500:])
        info = json.loads((review/'logo-preflight.json').read_bytes())
        if info['source_sha256'] != model['sha256']:
            raise ValueError('Source changed after download')
        print('STEP logo preflight:', review, 'matches:', [m['form'] for m in info.get('matches',[])], flush=True)
        files = [('before',source)]
        if info.get('candidate'):
            files.append(('candidate-views',review/source.name))
        for label, file in files:
            cmd = [sys.executable, '-B', str(Path(__file__).with_name('step_views.py')), str(file), str(folder/label)]
            subprocess.run(cmd, timeout=240, check=True)
    except (OSError, RuntimeError, ValueError, KeyError, subprocess.SubprocessError) as error:
        print('WARNING: STEP needs manual CAD review:', error, flush=True)
    print('STEP review required before embedding. Check color and contour views including bottom and sides:',folder,flush=True)

def records(b):
    return [dict(t.split('=',1) for t in l.split('|') if '=' in t) for l in b.decode('latin-1').splitlines() if l.startswith('|')]

def normalize(b):
    b=re.sub(GUID,b'<GUID>',b)
    return re.sub(rb'(\|[^|=\r\n]*ID=)(\{?)[0-9A-F]{16}(\}?)(?=\||\r|\n|$)',rb'\1\2<ID>\3',b)

def verify(archive,reference):
    docs={};report={};numbers={}
    with zipfile.ZipFile(archive) as z:
        for ext,record,key in [('schdoc','2','DESIGNATOR'),('pcbdoc','Pad','NAME')]:
            names=[n for n in z.namelist() if n.lower().endswith('.'+ext)]
            if len(names)!=1: raise ValueError(f'Expected one {ext}, got {names}')
            name=Path(names[0]).name;b=z.read(names[0]);rows=records(b)
            nums={r[key] for r in rows if r.get('RECORD')==record and r.get(key)}
            if not nums: raise ValueError(f'Empty {ext}: no pins/pads despite CLI success')
            numbers[ext]=nums;docs[name]=b
            report[ext]={'file':name,'bytes':len(b),'sha256':sha(b),'numbers':sorted(nums),'records':dict(Counter(r.get('RECORD','HEADER') for r in rows))}
            if ext=='pcbdoc': report['embedded_3d_records']=any(r.get('RECORD') in ['ComponentBody','Model'] for r in rows)
    if numbers['schdoc']!=numbers['pcbdoc']: raise ValueError('Pin/pad mismatch: '+str(numbers))
    report.update(pin_pad_match=True,altium_gui_verified=False)
    if reference:
        comparison={}
        with zipfile.ZipFile(reference) as z:
            for ext in ['schdoc','pcbdoc']:
                names=[n for n in z.namelist() if n.lower().endswith('.'+ext)]
                if len(names)!=1: raise ValueError('Reference must contain one document of each type')
                a=docs[report[ext]['file']];b=z.read(names[0])
                comparison[ext]={'identical_bytes':a==b,'identical_except_generated_ids':normalize(a)==normalize(b),'manual_bytes':len(b),'generated_bytes':len(a)}
        report['reference_comparison']=comparison
    return report,docs

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--id',required=True);p.add_argument('--output',required=True,type=Path)
    p.add_argument('--work-dir',required=True,type=Path,help='Assets and intermediate files outside output')
    p.add_argument('--node',default='node');p.add_argument('--source-dir',type=Path,help='Reuse downloaded Pro raw responses')
    p.add_argument('--download-only',action='store_true');p.add_argument('--reference-zip',type=Path)
    p.add_argument('--skip-3d',action='store_true',help='Explicitly omit the default STEP model download')
    a=p.parse_args();part=a.id.strip().upper();output=a.output.resolve();work=a.work_dir.resolve()
    if not re.fullmatch(r'C[0-9]+',part): p.error('--id must be an LCSC C-number')
    if work==output or output in work.parents or work in output.parents: p.error('Work and output must not contain one another')
    if output.exists() and any(output.iterdir()): p.error('Output is not empty; choose a new directory')
    output.mkdir(parents=True,exist_ok=True);work.mkdir(parents=True,exist_ok=True)
    item,paths=sources(part,output,a.source_dir.resolve() if a.source_dir else None)
    print('Raw Pro sources saved:',paths,flush=True)
    model=download_step(item,output,a.skip_3d)
    if a.download_only: return
    if model['status']=='downloaded': preflight_step(model,output,work,part)
    node=shutil.which(a.node)
    if not node: raise ValueError('Node.js not found; pass --node with discovered executable path')
    runtime=assets(work/'assets');title=item.get('display_title') or item.get('title') or part
    run=work/part;run.mkdir(exist_ok=True)
    spec={'sources':paths,'item':item,'projectName':title,'fileName':safe(title),'ui':runtime['ui.js'],'acorn':runtime['acorn.cjs'],
          'savingDirPath':str(run),'paramsPath':str(run/'params.json')}
    dump(run/'bridge-spec.json',spec)
    for stage,cmd in [('upgrade',[node,str(Path(__file__).with_name('official_bridge.cjs')),str(run/'bridge-spec.json')]),
                      ('conversion',[node,runtime['convert-node-server.js'],'--cmd','conversion','--params-path',spec['paramsPath']])]:
        res=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=180)
        log=res.stdout.decode('utf-8',errors='replace');(run/(stage+'.log')).write_text(log,encoding='utf-8')
        if res.returncode or (stage=='conversion' and not re.search(r'\bsuccess:\s*true\b',log)): raise RuntimeError(f'{stage} failed; inspect {run/(stage+".log")}')
    report,docs=verify(run/(safe(title)+'.zip'),a.reference_zip)
    for name,b in docs.items(): (output/name).write_bytes(b)
    report.update(part=part,title=title,engine='Official Chameleon 4.1.73',asset_sha256=HASHES,model_download=model,
                  route=['npnp Pro API','official UI protocol upgrade','official Chameleon Altium encoder'])
    dump(output/'verification.json',report)
    dump(output/'provenance.json',{'ui':UI_URL,'engine':ENGINE_URL,'parser':ACORN_URL,'step_endpoint':STEP,'sha256':HASHES,
         'note':'Official upgrade functions extracted by AST; official engine unmodified. No third-party geometry conversion.'})
    archive=output/('Altium_'+safe(title)+'_'+datetime.date.today().isoformat()+'.zip')
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
        for f in output.rglob('*'):
            if f.is_file() and f!=archive: z.write(f,safe(title)+'/'+f.relative_to(output).as_posix())
    print(json.dumps(report,ensure_ascii=True,indent=2));print('Exported:',archive)

if __name__=='__main__':
    try: main()
    except Exception as e: print('ERROR:',str(e),file=sys.stderr);sys.exit(1)
