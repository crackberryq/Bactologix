"""Retrieve cited manual passages from packaged documents and immutable local pipeline Git blobs."""
from collections import Counter
from functools import lru_cache
import json
from packaging.version import InvalidVersion, Version
import math
import os
import posixpath
from pathlib import Path
import re
import selectors
import subprocess
import tempfile
from time import monotonic
from urllib.parse import quote, urlsplit, urljoin

from . import __version__
from .catalog import DATA, PIPELINES, supported
from .release_contract import approval


INDEX = DATA / 'lucy_manuals.json'
MAX_FILES = 48
MAX_FILE_BYTES = 256 * 1024
MAX_SOURCE_BYTES = 1024 * 1024
SECTION_CHARS = 850
SKIP = re.compile(r'^(?:change(?:log)?|release(?:s|_|-))', re.I)
ROOT_MANUALS = ('README.md','DESIGN.md','ARCHITECTURE.md','DEVELOPMENT.md','CONTRIBUTING.md')
DOC_ROOTS = ('docs','adr','architecture')
TOOL_NAME = r'(?:hybas|basis|genescope|micpscope)'
VERSION_TERM = r'(?:\d+(?:\.\d+){0,2}(?:(?:rc|a|b)\d+)?)'
VERSION_QUERY = re.compile(r'\b'+TOOL_NAME+r'[ _-]*(?:version[ _-]*)?v?('+VERSION_TERM+r')\b|'
                           r'\b(?:version|release)\s+v?('+VERSION_TERM+r')\b|\bv('+VERSION_TERM+r')\b', re.I)
HEADING = re.compile(r'^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$')
DOI = re.compile(r'\b10\.\d{4,9}/[-._;()/:A-Z0-9]+', re.I)
STOP = set('''a an and are as at be by can could did do does for from has have how i in into is it
    me my of on or our that the their them there these this those to was we what when which who why
    will with would you your any does please tell about would should use using work works need
    explain procedure manual manuals documentation meaning'''.split())
LINK = re.compile(r'(?<!!)\[([^\]]{1,150})\]\(([^)\s]{1,500})\)')
ALIAS = {'foundation':'design','foundations':'design','architecture':'design','architectural':'design',
         'underpinnings':'design','philosophy':'design','designed':'design','rationale':'reason',
         'decides':'decide','decisions':'decision','deciding':'decide','recon':'racon', 'genescope':'micpscope', 'assemblies':'assembly', 'assembling':'assembly', 'assemble':'assembly',
         'polishers':'polish', 'polisher':'polish', 'polishing':'polish', 'polished':'polish',
         'environments':'environment', 'results':'result', 'resources':'resource', 'samples':'sample',
         'isolates':'isolate', 'drafts':'draft', 'reports':'report', 'sequences':'sequence',
         'settings':'setting', 'strategies':'strategy', 'runs':'run', 'rounds':'round'}


def _anchor(title):
    return re.sub(r'[^\w -]', '', title.casefold()).replace(' ', '-')


def _clean_line(line):
    # Strip link syntax but retain cited DOI identifiers. Do not interpret HTML.
    line = re.sub(r'!?\[([^\]]*)\]\(([^)\s]+)\)', lambda m:
                  m[1] + (' ' + m[2] if DOI.search(m[2]) and not DOI.search(m[1]) else ''), line)
    return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', '', line).replace('`', '')).strip()


def sections(path, text):
    """Split by headings, then pack complete paragraphs where possible."""
    title = Path(path).stem.replace('-', ' ').replace('_', ' ')
    anchor, buffer, links, seen = '', [], [], Counter()
    sections = []
    section_start = 1
    def flush():
        if buffer:
            text = ' '.join(buffer).strip()
            if text:
                sections.append({'title': title, 'anchor': anchor, 'path': path, 'line': section_start, 'text': text, **({'links': list(links)} if links else {})})
            buffer.clear()
            links.clear()
    fence = ''
    for n, raw in enumerate(text.splitlines(), 1):
        stripped = raw.strip()
        if stripped.startswith(('```','~~~')):
            marker = stripped[:3]
            if not fence or marker == fence:
                fence = '' if fence else marker
            continue
        if fence or stripped.startswith('<!--'):
            continue
        head = HEADING.match(raw)
        if head:
            flush()
            title = _clean_line(head[2])[:150]
            base = _anchor(title)
            anchor = base + (f'-{seen[base]}' if seen[base] else '')
            seen[base] += 1
        elif stripped:
            references = [{'title': _clean_line(label)[:100], 'href': href} for label,href in LINK.findall(raw)]
            line = _clean_line(raw)
            if not line:
                continue
            for part in re.findall(r'.{1,800}(?:\s+|$)|\S{1,800}', line):
                if sum(len(x) + 1 for x in buffer) + len(part) > SECTION_CHARS:
                    flush()
                if not buffer:
                    section_start = n
                buffer.append(part.strip())
                for link in references:
                    if link not in links and len(links) < 5:
                        links.append(link)
        elif sum(len(x) + 1 for x in buffer) > SECTION_CHARS // 2:
            flush()
    flush()
    return sections


def _manual(path):
    p = Path(path)
    return (path in ROOT_MANUALS or path == 'compatibility/README.md' or p.parts and p.parts[0] in DOC_ROOTS and len(p.parts) <= 5
            and p.suffix.lower() in ('.md', '.txt') and not any(SKIP.match(part) for part in p.parts[1:])
            and not set(p.parts) & {'..','results','examples','tests','releases','archive','reference-data'})


@lru_cache(maxsize=1)
def _packaged():
    data = json.loads(INDEX.read_text(encoding='utf-8'))
    if data['version'] != __version__:
        return ()
    return tuple(data['sections'])


def _git(repo, *args, payload=None):
    env = dict(os.environ, GIT_NO_LAZY_FETCH='1', GIT_NO_REPLACE_OBJECTS='1',
               GIT_OPTIONAL_LOCKS='0', GIT_TERMINAL_PROMPT='0', GIT_ALLOW_PROTOCOL='')
    for name in ('GIT_DIR','GIT_WORK_TREE','GIT_INDEX_FILE','GIT_OBJECT_DIRECTORY','GIT_ALTERNATE_OBJECT_DIRECTORIES'):
        env.pop(name, None)
    command = ['git','-c','core.fsmonitor=false','-C',str(repo),*args]
    # Bound both the variable-size recursive tree listing and the blob stream.
    # A malformed installed repository cannot grow the model worker's memory.
    with tempfile.TemporaryFile() as input_data:
        if payload:
            input_data.write(payload)
            input_data.seek(0)
        with subprocess.Popen(command, stdin=input_data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              env=env) as proc, selectors.DefaultSelector() as selector:
            out = bytearray()
            deadline = monotonic() + 5
            try:
                selector.register(proc.stdout, selectors.EVENT_READ)
                while len(out) <= MAX_SOURCE_BYTES + 8192:
                    if not selector.select(max(0, deadline - monotonic())):
                        raise ValueError('Manual lookup timed out.')
                    block = os.read(proc.stdout.fileno(), 65536)
                    if not block:
                        if proc.wait(timeout=max(0, deadline-monotonic())):
                            raise ValueError('The pinned Git manual is unavailable.')
                        return bytes(out)
                    out.extend(block)
                raise ValueError('The pipeline manual index exceeds the lookup budget.')
            finally:
                if proc.poll() is None:
                    proc.kill()


@lru_cache(maxsize=8)
def _pipeline_sections(repo, commit):
    # Read blobs at the pinned hash, never paths in the working tree, report
    # folders or input folders. Git filtering excludes directory traversal and symlinks.
    top = Path(_git(repo, 'rev-parse','--show-toplevel').decode().strip()).resolve()
    if top != repo:
        return ()
    listing = _git(repo, 'ls-tree','-rlz',commit,'--',*ROOT_MANUALS,*DOC_ROOTS,'compatibility/README.md')
    paths, total = [], 0
    for item in listing.split(b'\0'):
        if not item:
            continue
        meta, raw_path = item.split(b'\t',1)
        mode, kind, sha, size = meta.split()
        path = raw_path.decode('utf-8', errors='replace')
        if kind != b'blob' or mode not in (b'100644',b'100755') or not _manual(path):
            continue
        n = int(size)
        if n <= 0 or n > MAX_FILE_BYTES or total+n > MAX_SOURCE_BYTES:
            continue
        paths.append((path,sha,n))
        total += n
        if len(paths) >= MAX_FILES:
            break
    if not paths:
        return ()
    # A single batch process returns only the selected blobs at their known sizes.
    data = _git(repo, 'cat-file','--batch', payload=b''.join(sha+b'\n' for _,sha,_ in paths))
    docs, pos = [], 0
    for path,sha,n in paths:
        header_end = data.index(b'\n',pos)
        if data[pos:header_end].split() != [sha,b'blob',str(n).encode()]:
            return ()
        start = header_end + 1
        doc = data[start:start+n].decode('utf-8', errors='replace')
        docs.extend(sections(path,doc))
        pos = start + n + 1
    return tuple(docs)


def _release_label(record):
    versions = record.get('version') or {}
    label = versions.get('ref') or versions.get('name') or ''
    return label if isinstance(label,str) and re.fullmatch(r'[\w. +~-]{1,100}',label) else ''


def _version(label):
    token = re.search(r'(?<![a-z0-9])v?('+VERSION_TERM+r')(?![.a-z0-9])',label,re.I)
    if token:
        try:
            return Version(token[1])
        except InvalidVersion:
            pass
    return None


def _version_matches(requested, candidate):
    if candidate is None:
        return False
    if requested.isdigit():
        return candidate.major == int(requested)
    if re.fullmatch(r'\d+\.\d+',requested):
        return candidate.release[:2] == tuple(map(int, requested.split('.')))
    return Version(requested) == candidate


def _sources(store, context, words, explicit, hashes, previous):
    if store is None:
        return
    rid = context.get('run_id') or context.get('last_run')
    run = store.get('runs',rid) if isinstance(rid,str) else None
    named = set(PIPELINES).intersection(words)
    preferred = context.get('tool') or context.get('pipeline')
    if not named and isinstance(preferred,str) and ALIAS.get(preferred,preferred) in PIPELINES:
        named = {ALIAS.get(preferred,preferred)}
    for tool in PIPELINES:
        if named and tool not in named or run and not named and run.get('tool') != tool:
            continue
        iid = store.get('settings','active-'+tool)
        active = store.get('installs',iid) if iid else None
        frozen = run if run and run.get('tool') == tool else {}
        requested = []
        if explicit or hashes or previous:
            rows = [i for i in store.all('installs') if i.get('tool') == tool and i.get('ready')]
            active_commit = ((active or {}).get('version') or {}).get('commit')
            current = _version(_release_label(active or {}))
            for installed in rows:
                commit = (installed.get('version') or {}).get('commit')
                label = _release_label(installed)
                version = _version(label)
                if hashes and isinstance(commit,str) and any(commit.startswith(h) for h in hashes):
                    requested.append((installed, commit, label, 'requested commit'))
                elif explicit and any(_version_matches(v,version) for v in explicit):
                    requested.append((installed, commit, label,'requested release'))
                elif previous and not explicit and not hashes and current and version and version < current and commit != active_commit:
                    requested.append((installed,commit,label,'previous installed release'))
            if previous and not explicit and not hashes and requested:
                newest = max(_version(entry[2]) for entry in requested)
                requested = [entry for entry in requested if _version(entry[2]) == newest]
            # For a major/minor shorthand prefer the exact matching active version,
            # otherwise the latest matching installed release. Never label a
            # differently numbered active run as the requested historic version.
            if explicit and requested:
                requested.sort(key=lambda i:(i[1] == active_commit,_version(i[2]) or Version('0')), reverse=True)
                selected = []
                for version in explicit:
                    row = next((item for item in requested if _version_matches(version,_version(item[2]))),None)
                    if row and row not in selected:
                        selected.append(row)
                requested = selected + [i for i in requested if i[3] == 'requested commit']
        elif frozen:
            installed = (store.get('installs',frozen['installation']) if frozen.get('installation') else None) or active
            commit = frozen.get('commit')
            label = _release_label(installed or {}) if commit == ((installed or {}).get('version') or {}).get('commit') else ''
            requested = [(installed,commit,label,'saved run')]
        elif active:
            requested = [(active,(active.get('version') or {}).get('commit'),_release_label(active),'active installation')]
        seen = set()
        for installed,commit,label,scope in requested:
            if (not installed or not installed.get('ready') or installed.get('tool') != tool
                    or not isinstance(installed.get('source'),str) or not isinstance(commit,str)
                    or not re.fullmatch('[a-f0-9]{40}',commit) or commit in seen or not supported(tool,commit,store)):
                continue
            try:
                docs = _pipeline_sections(Path(installed['source']).resolve(strict=True),commit)
            except (OSError,ValueError,UnicodeError,subprocess.SubprocessError):
                continue
            seen.add(commit)
            yield tool,commit,scope,label,docs


@lru_cache(maxsize=4096)
def _words(text):
    return frozenset(ALIAS.get(w,w) for w in re.findall(r'[a-z][a-z0-9]*',text.casefold()) if w not in STOP)


def _upstream(store, tool, version):
    if tool == 'bactologix':
        return ''
    spec = PIPELINES[tool]
    if version in (spec['commit'], *spec.get('previous_commits', ())):
        return spec['repo']
    contract = approval(store, tool, version)
    if contract and contract.get('commit') == version:
        return spec['repo']
    return ''


def _references(row, source_url, local_paths):
    refs = []
    for link in row.get('links', ()):
        try:
            href = urlsplit(link['href'])
            if not source_url and not href.scheme and not href.netloc and not href.query:
                if href.path.startswith('/'):
                    continue
                path = posixpath.normpath(posixpath.join(posixpath.dirname(row['path']), href.path)) if href.path else row['path']
                if path not in local_paths:
                    continue
                ref = {'title':link['title'], 'path':path}
                if href.fragment:
                    ref['anchor'] = href.fragment
            else:
                url = urljoin(source_url,link['href'])
                parts = urlsplit(url)
                if (parts.scheme != 'https' or parts.username or parts.password or parts.query
                        or parts.hostname not in {'doi.org','github.com','geneontology.org'}):
                    continue
                ref = {'title': link['title'], 'url': url}
        except ValueError:
            continue
        refs.append(ref)
        if len(refs) == 3:
            break
    return refs


def retrieve(store, query, context=None, *, limit=3, byte_budget=2000):
    if not isinstance(query,str) or not query.strip() or limit <= 0 or byte_budget < 160:
        return []
    words = _words(query[:2000])
    if not words:
        return []
    context = context if isinstance(context,dict) else {}
    primary = query.splitlines()[0]
    explicit = [next(v for v in m if v) for m in VERSION_QUERY.findall(primary)]
    hashes = re.findall(r'\b(?:commit|sha)\s+([a-f0-9]{6,40})\b',primary,re.I)
    previous = bool(re.search(r'\b(?:previous|older|prior)\s+(?:installed\s+)?(?:version|release)',primary,re.I))
    named_run = re.findall(r'\brun-[a-z0-9_-]+\b',primary,re.I)
    if len(set(named_run)) == 1:
        context = {**context,'run_id':named_run[0].lower()}
    known = [('bactologix',__version__,'packaged Bactologix manual','',_packaged())]
    # An explicitly requested release must have its own evidence. Avoid
    # substituting the current application's generic guidance in that case.
    sources = ([] if explicit or hashes or previous else known) + list(_sources(store,context,words,explicit,hashes,previous))
    entries, counts = [], Counter()
    for tool,version,scope,label,docs in sources:
        for row in docs:
            title_words = _words(row['title']+' '+Path(row['path']).stem.replace('-', ' ').replace('_',' '))
            content_words = _words(row['text'])
            hits = words.intersection(title_words | content_words)
            if hits:
                counts.update(hits)
                entries.append((tool,version,scope,label,row,title_words,content_words))
    total = sum(len(docs) for *_,docs in sources)
    weights = {word: math.log1p(total/(hits+1)) for word,hits in counts.items()}
    def score(item):
        tool, _, _, _, row, title, body = item
        overlap = words & (body | title)
        weight = sum(weights[w]*(2.5 if w in title else 1) for w in overlap)
        return weight * (1+len(overlap)/(len(words)+1)) * (1.15 if tool in words else 1)
    ranked = sorted(entries,key=score,reverse=True)
    # A low-scoring mention is poor support for an answer even when there is
    # space after the relevant passage. Leave that space unused.
    if ranked:
        floor = score(ranked[0]) * 0.35
        ranked = [entry for entry in ranked if score(entry) >= floor]
    primary_tools = set(PIPELINES) & _words(primary)
    distinct = []
    if len(primary_tools) > 1:
        for tool in sorted(primary_tools,key=lambda t: primary.casefold().find(t)):
            hit = next((entry for entry in ranked if (entry[0] == tool or tool in _words(entry[4]['title']))),None)
            if hit and hit not in distinct:
                distinct.append(hit)
    elif len(explicit) > 1:
        for version in explicit:
            hit = next((entry for entry in ranked if _version_matches(version,_version(entry[3]))),None)
            if hit and hit not in distinct:
                distinct.append(hit)
    paths = {(tool,version):{row['path'] for row in docs} for tool,version,_,_,docs in sources}
    chosen, seen = [], set()
    for tool,version,scope,label,row,_,_ in [*distinct,*ranked]:
        key = (tool,version,row['path'],row['anchor'])
        if key in seen:
            continue
        relative = row['path']
        source_id = tool if tool == 'bactologix' else tool+'@'+version[:12]
        ref = {'id': f'{source_id}:{relative}#{row["anchor"] or "document"}', 'title':row['title'],
               'path':relative, 'line':row['line'], 'version':version, 'pipeline':tool, 'scope':scope}
        repo = _upstream(store, tool, version)
        if repo:
            ref['url'] = f'https://github.com/{repo}/blob/{version}/{quote(relative, safe="/")}#L{row["line"]}'
        if label:
            ref['release'] = label
        references = _references(row,ref.get('url',''),paths[(tool,version)])
        if references:
            ref['references'] = references
        doi = DOI.search(row['text'])
        if doi:
            ref['doi'] = doi[0].rstrip('.,;)')
            ref['doi_url'] = 'https://doi.org/'+ref['doi']
        ref['excerpt'] = row['text']
        budget = min(byte_budget,10000)
        if len(chosen) + 1 < min(len(distinct),limit):
            budget = budget * (len(chosen)+1) // min(len(distinct),limit)
        used = len(json.dumps(chosen+[ref], ensure_ascii=False, separators=(',',':')).encode())
        if used > budget:
            maximum = len(ref['excerpt'].encode()) - (used-budget) - 4
            if maximum < 75:
                continue
            ref['excerpt'] = ref['excerpt'].encode()[:maximum].decode(errors='ignore').rsplit(' ',1)[0]+'…'
        chosen.append(ref)
        seen.add(key)
        if len(chosen) >= min(limit,10):
            break
    return chosen


@lru_cache(maxsize=1)
def _advice_vocabulary():
    """Find named subjects in the packaged headings, including tool and setting names."""
    terms = set()
    for heading in {s['title'] for s in _packaged()}:
        # Tool names retain capitals within sentence-case headings. Operating
        # topics such as "Swap recommendation" also have short label headings.
        words = list(re.finditer(r'\b[A-Za-z][A-Za-z0-9]*\b', heading))
        for index, match in enumerate(words):
            name = match[0]
            named = (not name.islower() and (index > 0 or not name.istitle()))
            label = index == 0 and len(words) < 5 and words[-1][0].casefold() in {
                'recommendation', 'allowance', 'configuration', 'choices', 'policy', 'options', 'settings', 'strategy'}
            if named or label:
                terms.update(word for word in _words(name) if len(word) >= 3)
    # Pipeline manuals also name supported platforms with capitals within a
    # sentence even if they do not have their own heading. Require repeated
    # occurrences outside sentence starts to exclude incidental proper nouns.
    names = Counter()
    for row in _packaged():
        for match in re.finditer(r'(?<=[a-z]) (?:the |a )?([A-Z][A-Za-z0-9]{3,})\b', row['text']):
            names.update(_words(match[1]))
    terms.update(name for name, count in names.items() if count >= 3)
    return frozenset(terms)


def _edit_distance(term, word):
    """Optimal string alignment distance, including one adjacent transposition."""
    prior = list(range(len(word) + 1))
    previous = prior
    for i, letter in enumerate(term, 1):
        row = [i]
        for j, other in enumerate(word, 1):
            edits = min(row[j-1] + 1, prior[j] + 1, prior[j-1] + (letter != other))
            if i > 1 and j > 1 and letter == word[j-2] and term[i-2] == other:
                edits = min(edits, previous[j-2] + 1)
            row.append(edits)
        previous, prior = prior, row
    return prior[-1]


@lru_cache(maxsize=512)
def _advice_term(word):
    vocabulary = _advice_vocabulary()
    if word in vocabulary:
        return word
    if not 5 <= len(word) <= 28:
        return None
    # Correct only an unambiguous close spelling of a documented subject.
    # Longer tool names tolerate more keyboard errors than short acronyms.
    allowance = min(3, len(word) // 3)
    nearby = sorted((_edit_distance(word, candidate), candidate) for candidate in vocabulary
                    if abs(len(word) - len(candidate)) <= allowance and
                    len(set(word) & set(candidate)) >= max(3, len(set(word)) - allowance))
    if (nearby and nearby[0][0] <= allowance and
            (len(nearby) == 1 or nearby[0][0] < nearby[1][0])):
        return nearby[0][1]
    return None


def topics_for(message):
    """Return normalized named manual subjects, in the order the person mentioned them."""
    if not isinstance(message, str):
        return []
    topics = []
    for word in re.findall(r'[a-z][a-z0-9]*', message.casefold()[:2000]):
        if word not in STOP:
            topic = _advice_term(ALIAS.get(word, word))
            if topic and topic not in topics:
                topics.append(topic)
    # A pipeline normally scopes the other subjects (e.g. "HybAs AWARE").
    subjects = [t for t in topics if t not in PIPELINES and t != 'bactologix']
    return (subjects or topics)[:8]


def advice_sources(store, message, *, context=None, byte_budget=2400):
    """Retrieve distinct passages for a multi-topic question within one shared budget."""
    topics = topics_for(message)
    if not topics or byte_budget < 160:
        return topics, []
    primary = message.splitlines()[0]
    qualifiers = [m[0] for m in VERSION_QUERY.finditer(primary)]
    qualifiers.extend(re.findall(r'\b(?:commit|sha)\s+[a-f0-9]{6,40}\b|'
                                r'\b(?:previous|older|prior)\s+(?:installed\s+)?(?:version|release)\b',
                                primary, re.I))
    pipelines = re.findall(r'\b'+TOOL_NAME+r'\b', primary, re.I)
    if not pipelines and isinstance(context, dict):
        pipeline = context.get('tool') or context.get('pipeline')
        if pipeline in PIPELINES:
            pipelines.append(pipeline)
    # Preserve exact version/run restrictions even when looking up one subject.
    qualifiers.extend(re.findall(r'\brun-[a-z0-9_-]+\b', primary, re.I))
    groups = {}
    for topic in topics:
        query = ' '.join([topic, *pipelines, *qualifiers])
        candidates = retrieve(store, query, context=context, limit=10, byte_budget=10000)
        matching = [ref for ref in candidates if topic in _words(ref['title'])]
        if not matching:
            matching = [ref for ref in candidates if topic in _words(ref['excerpt'])]
        if matching:
            # A passage which defines its subject in the opening sentence
            # remains informative after excerpt truncation.
            def topicality(item):
                title = item['title']
                # "stage-aware" describes an export; the separate capitalized
                # product term "AWARE" names the actual workflow option.
                named = any(word.isupper() or word[1:].islower() and word[0].isupper()
                            for word in re.findall(r'(?<![-\w])' + re.escape(topic) + r'\b', title, re.I))
                starts_with_subject = topic in _words(' '.join(item['excerpt'].split()[:4]))
                return (len(_words(primary) & (_words(title) - {topic})), named,
                        starts_with_subject, topic in _words(item['excerpt'].partition('. ')[0]))
            ref = max(matching, key=topicality)
            if ref['id'] not in groups:
                groups[ref['id']] = {**ref, 'topics': []}
            groups[ref['id']]['topics'].append(topic)

    # Budget fairly across subjects, leaving enough actual passage for each.
    # Path, line and version always identify the original source. External
    # links are optional when their encoded size would crowd out the passage.
    def size(value):
        return len(json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode())
    remaining = min(byte_budget, 10000) - 2
    result = []
    for index, ref in enumerate(groups.values()):
        share = remaining // (len(groups) - index)
        excerpt = ref.pop('excerpt').encode()
        ref['excerpt'] = ''
        for key in ('references', 'doi_url', 'doi'):
            if size(ref) + min(len(excerpt), 220) > share:
                ref.pop(key, None)
        room = share - size(ref) - 8
        if room < min(len(excerpt), 75):
            continue
        if len(excerpt) <= room:
            ref['excerpt'] = excerpt.decode()
        else:
            ref['excerpt'] = excerpt[:room].decode(errors='ignore').rsplit(' ', 1)[0] + '…'
        while size(ref) > share and ' ' in ref['excerpt']:
            ref['excerpt'] = ref['excerpt'].rsplit(' ', 1)[0] + '…'
        if size(ref) <= share:
            result.append(ref)
            remaining -= size(ref) + 1
    return topics, result
