"""Read local capacity and the native observer's per-job resource measurements."""
import math
import re
import shutil

from . import hardware, telemetry
from .store import now


ID = re.compile(r'\b(?:job|run)-[a-z0-9_-]+\b', re.I)
RESOURCE = re.compile(r'\b(?:resources?|resource usage|cpu|cores?|threads?|ram|memory|swap|disk|storage|free space|disk space)\b')
REQUEST = re.compile(r'^(?:(?:please|now|lucy|ok|okay)\s+|(?:could|can|would) you )*'
                     r'(?:(?:check|show(?: me)?|list|inspect|report|read|measure|monitor|refresh)\b|'
                     r'(?:live |current |available |host |job |workspace )*(?:resources?|usage|capacity)\b|'
                     r'(?:what|which|how much|how many|is there|are there|do (?:we|i) have)\b)')
CONFIGURATION = re.compile(r'\b(?:should|best|recommend|set|change|increase|decrease|allocate|allocation|budget|defaults?|'
                           r'settings?|configured|saved|database|databases|estimate|install|release|clear|cleanup|delete|threshold)\b')
SCOPE = re.compile(r'\b(?:this|that|the selected|the current|my last|the last) (?:run|draft)\b')


def _value(value, unit):
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        return 'unavailable'
    return f'{value:,.1f}'.removesuffix('.0') + ' ' + unit


def _capacity(store):
    try:
        data = hardware.compute_capacity()
    except (OSError, ValueError):
        data = {}
    cpu, memory = data.get('cpu', {}), data.get('memory', {})
    try:
        disk = shutil.disk_usage(store.home).free / 2**30
    except OSError:
        disk = None
    return [f'Bactologix host capacity at {data.get("checked_at") or now()}',
            f'CPU capacity: {_value(cpu.get("available"), "usable logical cores")}.',
            f'Available RAM: {_value(memory.get("available_mb"), "MiB")}. Available swap: {_value(memory.get("swap_available_mb"), "MiB")}.',
            f'Free space on the workspace filesystem ({store.home}): {_value(disk, "GiB")}.']


def _usage(store, job):
    record = telemetry.view(store.get('job_telemetry', job['id']), job)
    rid = job['payload'].get('run_id')
    name = f'{job["id"]} · {rid + " · " if rid else ""}{job["status"]}'
    if not record:
        return [f'{name}. No resource measurement has been recorded for this job.']
    stamp = record.get('updated_at') or 'unknown time'
    latest = record.get('latest') or {}
    if record['live']:
        text = (f'{name}. Live job measurement at {stamp}. CPU {_value(latest.get("cpu_percent"), "%")} '
                f'(100% = one logical core), process RAM (RSS) {_value(latest.get("rss_mb"), "MiB")}.')
        if record.get('partial_process_tree'):
            text += ' The worker could measure only part of the process tree.'
        return [text]
    reason = 'The last reading is stale.' if record['stale'] else 'There is no live reading for this job.'
    text = f'{name}. {reason} Last resource record at {stamp}.'
    if record.get('samples', 0):
        text += (f' Recorded peak process RAM (RSS) {_value(record.get("peak_rss_mb"), "MiB")},'
                 f' observed CPU time {_value(record.get("observed_cpu_s"), "seconds")}.')
    return [text]


def answer(store, message, context, snapshot=None, *, inferred=None):
    query = message.casefold().strip(' .?!')
    if (inferred or RESOURCE.search(query)) and re.search(r'\b(?:gpu|vram|video|network|bandwidth|latency|temperature|'
            r'wattage|yesterday|trend|remote|another machine|other machine)\b|\b[A-Z]:[/\\]?', message, re.I):
        return {'text': 'I can read current local CPU, RAM, swap and free space on the workspace filesystem, or the recorded CPU and RAM for a named job. Which should I check?', 'context': context}
    if inferred:
        from .lucy_read_hints import RESOURCE_ROUTES, resource_scope
        if (inferred not in RESOURCE_ROUTES or not resource_scope(query) or CONFIGURATION.search(query)
                or not re.search(r'\b(?:headroom|horsepower|footprint|breathing room|capacity|processor|memory|ram|cpu|resources?|utilization)\b', query)):
            return {'text': 'Do you mean current host capacity or the measured CPU and RAM for a particular job? Give its job or run ID for job measurements.', 'context': context}
        if inferred == 'job_resource_usage' and not (ID.search(query) or SCOPE.search(query)):
            return {'text': 'Which job or run should I check? Give me its exact ID.', 'context': context}
        if inferred == 'host_capacity' and re.search(r'\b(?:job|run|task|isolate|sample)\b', query):
            return {'text': 'Which job or run should I check? Give me its exact ID.', 'context': context}
    else:
        if (not RESOURCE.search(query) or not REQUEST.match(query) or CONFIGURATION.search(query)
                or re.search(r'\b(?:how to|how do i|help|catalogue|catalog|open|go to|button|page)\b', query)):
            return None
        if 'draft' in query and not re.search(r'\b(?:usage|resources?|consuming|using|live|free|available)\b', query):
            return None
        if re.match(r'^(?:what|which|how|is there|are there|do)\b', query) and not re.search(
                r'\b(?:available|free|left|remaining|used|using|usage|use|have|capacity|live|now|current|'
                r'running|consuming|consumption|spare|utilization)\b', query):
            return None
    ids = set(ID.findall(query))
    ctx = dict(context)
    def reply(lines):
        return {'text':'\n'.join(lines), 'context':ctx}
    if len(ids) > 1:
        return reply(['Which one job or run should I check? Give its exact ID.'])
    ref = next(iter(ids), None)
    if ref is None and SCOPE.search(query):
        ref = (snapshot if isinstance(snapshot, dict) else {}).get('run_id') or ctx.get('last_run')
        if not isinstance(ref, str) or not ref.startswith('run-'):
            return reply(['Which run should I check? Give me its exact run ID.'])
    if ref is None and re.search(r'\b(?:for (?!the (?:workspace|host|machine)|this (?:workspace|machine))|(?:my|the) (?:job|run)\b)', query):
        return reply(['Which job or run should I check? Give me its exact ID.'])
    if ref and ref.startswith('job-'):
        job = store.job(ref)
        return reply(_usage(store, job) if job else [f'I couldn’t find {ref} in this workspace.'])
    if ref:
        if not store.get('runs', ref):
            return reply([f'I couldn’t find {ref} in this workspace.'])
        jobs = [j for j in store.jobs() if j['payload'].get('run_id') == ref]
        lines = [f'Resource observations for {ref}.']
        if not jobs:
            lines.append('No job has recorded resource use for this run.')
    else:
        lines = _capacity(store)
        jobs = [j for j in store.jobs() if j['status'] == 'running']
        if not jobs:
            lines.append('There are no running jobs in this workspace.')
    for job in jobs[:10]:
        lines.extend(_usage(store, job))
    if len(jobs) > 10:
        lines.append(f'Showing the newest 10 of {len(jobs)} jobs. Give a job ID to see its measurements.')
    return reply(lines)
