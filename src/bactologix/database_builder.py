"""Sample-free GeneScope reference builds launched from setup."""
import hashlib
import json
from pathlib import Path
import shutil
import yaml
from functools import lru_cache
from .application_package import application
from . import maintenance
from .local import local_path
from .runs import tree_digest
from .store import identifier, now


def available(store):
    item = store.get('installs', store.get('settings','active-micpscope'))
    return bool(item and item.get('ready') and (Path(item['source'])/'DatabaseBuilder.smk').is_file())


def cleanup_candidate(store, key):
    """Bound a reviewed deletion to one completed native build and its creating job."""
    from .factory_reset import _managed_database
    record = store.get('database_builds', key)
    if not record:
        raise ValueError('That Database Builder record no longer exists. Refresh the built databases.')
    folder = store.home / 'maintenance' / key
    destination = Path(record.get('destination') or '')
    result = destination / 'database'
    blocked, paths, deletions = [], [], []
    if record.get('status') != 'completed':
        blocked.append('Only a completed reference build can be deleted here.')
    job = store.job(record.get('job'))
    if (not job or job['status'] != 'succeeded' or record.get('id') != key or record.get('tool') != 'micpscope'
            or not _managed_database(store, 'database_builds', record, {job['id']: job}, legacy_build=True)
            or record.get('folder') != str(folder) or job['payload'].get('folder') != str(folder)
            or record.get('result_path') != str(result) or folder.resolve() != folder
            or result.is_symlink() or not result.is_dir() or not folder.is_dir()):
        blocked.append('The completed build, its creating job and its exact managed folders could not be verified.')
    if not blocked:
        paths = [str(folder), str(destination)]
        deletions.append({'kind':'database_builds', 'id':key, 'expected':record})
        registration_id = hashlib.sha256(str(result).encode()).hexdigest()
        registration = store.get('reference_packages', registration_id)
        if registration == {'path':str(result)}:
            deletions.append({'kind':'reference_packages', 'id':registration_id, 'expected':registration})
    return {'kind':'reference_build', 'id':key, 'label':f"{record.get('name', 'GeneScope')} · {record.get('version', '')} · {key}",
            'status':record.get('status'), 'paths':paths, 'record_deletions':deletions, 'blocked':blocked,
            'description':'Delete this generated reference package and its frozen build files. Original inputs and job history are retained.'}


def retained_reference_path(kind, key, body):
    """Locate the actual reference package in saved selections, including sequence settings."""
    from .runs import absolute_path, parse_config
    if kind == 'reference_packages':
        value = body.get('path')
    elif kind == 'database_builds':
        value = body.get('result_path')
    elif kind == 'database_locations' and key == 'micpscope':
        value = body.get('reference', {}).get('path')
    elif kind == 'configs' and key == 'micpscope':
        value = (parse_config(body) if isinstance(body, str) else body).get('reference_database')
    elif kind == 'runs' and body.get('tool') == 'micpscope':
        value = parse_config(body.get('config') or '{}').get('reference_database')
    elif kind == 'sequences':
        settings = body.get('settings', {}).get('micpscope', {})
        value = parse_config(settings.get('config') or '{}').get('reference_database')
    else:
        return None
    return absolute_path(value) if value else None


@lru_cache(maxsize=4)
def _starter(path, modified, size):
    source=Path(path)
    spec=yaml.safe_load(source.read_text())
    for group in ('proteins','regulatory'):
        for row in spec.get(group,[]):
            if 'path' in row:
                asset=Path(row['path'])
                row['path']=str((source.parent/asset).resolve()) if not asset.is_absolute() else str(asset)
    app=application(spec)
    annotations=spec.get('annotations',{})
    return {'path':str(source),'name':app['name'],'version':app['version'],'description':app['description'],
            'proteins':len(spec['proteins']),'regulatory':len(spec.get('regulatory',[])),
            'literature_records':len(annotations.get('literature_records',[])),
            'text':yaml.safe_dump(spec,sort_keys=False,allow_unicode=True)}


def starter(store):
    item=store.get('installs',store.get('settings','active-micpscope'))
    if not item: return None
    path=Path(item['source'])/'database_builder/references/micp-starter.yaml'
    if not path.is_file(): return None
    try:
        stat=path.stat()
        return _starter(str(path),stat.st_mtime_ns,stat.st_size)
    except (OSError,ValueError,KeyError,TypeError,yaml.YAMLError):
        return None


def validate(store, text):
    if not isinstance(text,str) or len(text)>2_000_000:
        raise ValueError('Provide a YAML/JSON specification up to 2 MB.')
    spec=yaml.safe_load(text)
    if not isinstance(spec,dict) or not isinstance(spec.get('proteins'),list) or not spec['proteins']:
        raise ValueError('Provide an application specification and at least one protein record.')
    application(spec)
    if not isinstance(spec.get('regulatory',[]),list): raise ValueError('regulatory must be a list')
    assets={}
    for row in spec['proteins']+spec.get('regulatory',[]):
        if not isinstance(row,dict): raise ValueError('Sequence records must be mappings')
        if 'path' in row:
            p=local_path(row['path'])
            if not p.is_file(): raise ValueError('Input FASTA not found: '+str(p))
            row['path']=str(p); assets[str(p)]=hashlib.sha256(p.read_bytes()).hexdigest()
    return spec,assets


def request(store,text,cores=2,memory_mb=2048):
    item=maintenance.installation(store,store.get('settings','active-micpscope'))
    if item['tool']!='micpscope' or not available(store):
        raise ValueError('Update GeneScope to a version with Database Builder and finish runner setup.')
    maintenance.check_deployment_path(store,item)
    spec,assets=validate(store,text)
    app=application(spec)
    if spec["schema_version"] == "2.0" and not (Path(item["source"])/"src/micpscope/application.py").is_file():
        raise ValueError("Update GeneScope before building application schema 2.0")
    key=identifier('reference')
    folder=store.home/'maintenance'/key
    folder.mkdir(parents=True)
    # Freeze supplied files so edits to the user's originals cannot alter a queued build.
    inputs=folder/'inputs'; inputs.mkdir()
    for n,(original,digest) in enumerate(assets.items()):
        target=inputs/(str(n)+'.fasta'); shutil.copyfile(original,target)
        if hashlib.sha256(target.read_bytes()).hexdigest()!=digest:
            raise ValueError('Input changed during snapshot: '+original)
        for row in spec['proteins']+spec.get('regulatory',[]):
            if row.get('path')==original: row['path']=str(target)
    specpath=folder/'references.yaml'; specpath.write_text(yaml.safe_dump(spec,sort_keys=False))
    shutil.copytree(item['source'],folder/'workflow',ignore=shutil.ignore_patterns('.git','.snakemake','__pycache__','*.pyc'))
    destination=store.home/'resources/micpscope'/(app['id']+'-'+app['version'])/key
    payload={'id':key,'tool':'micpscope','installation':item['id'],'commit':item['version']['commit'],
             'folder':str(folder),'destination':str(destination),'name':app['name'],'version':app['version'],'description':app['description'],'application':app,
             'input_sha256':assets,'snapshot_sha256':tree_digest(inputs),'spec_sha256':hashlib.sha256(specpath.read_bytes()).hexdigest(),
             'workflow_sha256':tree_digest(folder/'workflow'),
             'cores':maintenance._number(cores,'Threads',1024),'memory_mb':maintenance._number(memory_mb,'Memory (MB)',10000000)}
    store.put('database_builds',key,{**payload,'status':'queued','created':now()})
    return payload


def _execute(ctx):
    p=ctx.job['payload']; store=ctx.store; folder=Path(p['folder'])
    item=maintenance.installation(store,p['installation'])
    if item['version']['commit']!=p['commit']: raise ValueError('Installation changed; submit a new build')
    if tree_digest(folder/'workflow')!=p['workflow_sha256'] or tree_digest(folder/'inputs')!=p['snapshot_sha256'] or hashlib.sha256((folder/'references.yaml').read_bytes()).hexdigest()!=p['spec_sha256']:
        raise ValueError('Frozen build files changed; submit a new build')
    destination=Path(p['destination'])
    destination.mkdir(parents=True,exist_ok=False)
    cfg={'reference_spec':str(folder/'references.yaml'),'build_dir':str(destination),'threads':p['cores'],'memory_mb':p['memory_mb']}
    config=folder/'build.yaml'; config.write_text(yaml.safe_dump(cfg))
    row=store.get('database_builds',p['id']); row.update(status='running',job=ctx.job['id']); store.put('database_builds',p['id'],row)
    argv=maintenance.snake_command(store,item,folder,folder/'workflow/DatabaseBuilder.smk')
    argv[argv.index('--cores')+1]=str(p['cores'])
    argv+=['--configfile',str(config),'--resources','mem_mb='+str(p['memory_mb'])]
    try:
        ctx.write('Database Builder: validating references, retrieving sequences, indexing, packaging and verifying. No sample analysis.')
        ctx.command(argv,cwd=folder); ctx.check_cancel()
        result=destination/'database'
        receipt=json.loads((result/'completed.json').read_text())
        if receipt.get('status')!='completed' or receipt.get('checksums_sha256')!=hashlib.sha256((result/'checksums.json').read_bytes()).hexdigest():
            raise ValueError('Completed database receipt did not verify')
        row.update(status='completed',result_path=str(result),finished=now())
        ctx.write('Database registered: '+str(result))
    except BaseException as exc:
        row.update(status='failed',error=str(exc)); raise
    finally: store.put('database_builds',p['id'],row)


def execute(ctx):
    try:
        _execute(ctx)
    except BaseException as exc:
        from .engine import Cancelled
        row=ctx.store.get('database_builds',ctx.job['payload']['id'])
        if row:
            row.update(status='cancelled' if isinstance(exc,Cancelled) else 'failed', error=str(exc), job=ctx.job['id'], finished=now())
            ctx.store.put('database_builds',row['id'],row)
        raise
