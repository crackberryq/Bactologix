"""Version-pinned adapters with isolated outputs and immutable configurations."""
from __future__ import annotations
from contextvars import ContextVar
import copy
import csv
from functools import lru_cache
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import yaml
from .catalog import DATA, PIPELINES, supported
from .store import identifier, now
from . import __version__


from .storage_guard import mutation

def parse_config(text):
    # The same saved YAML is used by several panels in each refresh. Give every
    # caller its own object, including editors that update nested settings.
    if len(text) <= 16384:
        return copy.deepcopy(_small_config(text))
    return _parse_yaml(text)


def _parse_yaml(text):
    if len(text.encode()) > 2 * 1024 * 1024:
        raise ValueError("Configuration exceeds 2 MB")
    cfg = yaml.safe_load(text)
    if not isinstance(cfg, dict) or not all(isinstance(k, str) for k in cfg):
        raise ValueError("Configuration must be a YAML mapping with string keys")
    # Avoid recursive aliases, non-JSON scalars and infinite nesting in saved state.
    try:
        encoded = json.dumps(cfg, allow_nan=False)
    except (ValueError, TypeError, RecursionError) as exc:
        raise ValueError("Use ordinary YAML mappings, lists and scalar values; no recursive aliases or special values") from exc
    if len(encoded) > 4 * 1024 * 1024:
        raise ValueError("Expanded configuration exceeds 4 MB")
    return cfg


_small_config = lru_cache(maxsize=32)(_parse_yaml)


def template(tool):
    return (DATA / (tool + ".config.yaml")).read_text()


def valid_id(value):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}", value) or value in {".", ".."}:
        raise ValueError("Sample ID must use letters, numbers, underscores, dots or dashes (up to 100 characters)")
    return value


def absolute_path(value):
    path = Path(str(value)).expanduser()
    if not path.is_absolute():
        raise ValueError("Use an absolute Linux path (or ~/…). Windows users should use WSL paths.")
    path = path.resolve()
    if any(ch in str(path) for ch in "{}\n\r\t"):
        raise ValueError("Paths cannot contain braces, tabs or newlines")
    return path


def sample_record(sid, path, mode):
    valid_id(sid)
    folder = absolute_path(path)
    if not folder.is_dir():
        raise ValueError("Sample folder does not exist: " + str(folder))
    if mode not in {"hybrid", "ont_only", "illumina_only"}:
        raise ValueError("Unsupported read mode")
    return {'id': sid, 'path': str(folder), 'mode': mode, 'created': now()}


def register_sample_record(db, sample):
    row = db.execute("SELECT body FROM items WHERE kind='samples' AND id=? COLLATE NOCASE",
                     (sample['id'],)).fetchone()
    if row:
        existing = json.loads(row[0])
        if existing['path'] == sample['path'] and existing['mode'] == sample['mode']:
            return existing
        raise ValueError('That sample ID is already registered with different inputs')
    db.execute("INSERT INTO items(kind,id,body) VALUES ('samples',?,?)",
               (sample['id'], json.dumps(sample)))
    return sample


@mutation
def register_sample(store, sid, path, mode="hybrid"):
    sample = sample_record(sid, path, mode)
    with store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        return register_sample_record(db, sample)


@mutation
def remove_sample(store, sid, expected):
    """Unregister a sample and archive its idle runs without changing run records or files."""
    if not isinstance(sid, str) or not isinstance(expected, dict):
        raise ValueError("Choose a registered sample to remove.")
    valid_id(sid)
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT body FROM items WHERE kind='samples' AND id=?", (sid,)).fetchone()
        if row is None:
            raise ValueError("This sample is no longer registered. Refresh the sample list.")
        if json.loads(row[0]) != expected:
            raise ValueError("This sample registration changed. Refresh the sample list before removing it.")
        active = _active_run_ids(db)
        archived, kept = [], []
        for row in db.execute("SELECT body FROM items WHERE kind='runs'").fetchall():
            run = json.loads(row[0])
            sample = run.get("sample", {})
            if sample.get("id") != sid or sample.get("path") != expected["path"]:
                continue
            if run["id"] in active:
                kept.append(run["id"])
            elif not _is_archived(db, run["id"]):
                _set_archive(db, run["id"], True, "sample removed")
                archived.append(run["id"])
        db.execute("DELETE FROM items WHERE kind='samples' AND id=?", (sid,))
    return {"archived": archived, "active": kept}


def _active_run_ids(db):
    rows = db.execute("SELECT payload FROM jobs WHERE kind='workflow' AND status IN ('queued','running')").fetchall()
    return {json.loads(row[0]).get("run_id") for row in rows}


def run_visibility(db, rid):
    row = db.execute("SELECT body FROM items WHERE kind='run_visibility' AND id=?", (rid,)).fetchone()
    return json.loads(row[0]) if row else {}


def _is_archived(db, rid):
    return bool(run_visibility(db, rid).get('archived'))


def _set_archive(db, rid, archived, reason):
    body = {"id": rid, "archived": archived, "changed": now(), "reason": reason,
            "revision": identifier('visibility')}
    db.execute("INSERT INTO items VALUES ('run_visibility',?,?) ON CONFLICT(kind,id) DO UPDATE SET body=excluded.body",
               (rid, json.dumps(body)))


def check_archive_targets(db, ids, archived):
    if not isinstance(ids, list) or not ids or len(ids) > 500 or any(not isinstance(rid, str) for rid in ids):
        raise ValueError("Select between one and 500 saved runs.")
    ids = list(dict.fromkeys(ids))
    active = _active_run_ids(db) if archived else set()
    for rid in ids:
        if not db.execute("SELECT 1 FROM items WHERE kind='runs' AND id=?", (rid,)).fetchone():
            raise ValueError("The selected run no longer exists.")
        if rid in active:
            raise ValueError("Queued or running jobs stay visible. Wait for them to finish before archiving.")
    return ids


def archive_in_transaction(db, ids, archived):
    ids = check_archive_targets(db, ids, archived)
    for rid in ids:
        _set_archive(db, rid, archived, "removed from list" if archived else "restored")
    return ids


@mutation
def archive_runs(store, ids, archived=True):
    """Change list visibility atomically; frozen provenance, reports and files are retained."""
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        return archive_in_transaction(db, ids, archived)


def import_samples(store, text):
    from .sample_imports import commit
    return commit(store, text)


input_read_progress = ContextVar("input_read_progress", default=None)


def _fingerprint(path):
    """Stream a file once and reject replacement or mutation during the read."""
    digest = hashlib.sha256()
    report = input_read_progress.get()
    with path.open('rb') as handle:
        before = os.fstat(handle.fileno())
        consumed = 0
        if report:
            report(path, consumed, before.st_size)
        for block in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(block)
            if report:
                consumed += len(block)
                report(path, consumed, before.st_size)
        after = os.fstat(handle.fileno())
    current = path.stat()
    def identity(stat):
        return (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
    if identity(before) != identity(after) or identity(after) != identity(current):
        raise ValueError('Input changed while its content was being checked: ' + str(path))
    return {'path': str(path), 'size': after.st_size, 'mtime_ns': after.st_mtime_ns,
            'sha256': digest.hexdigest()}


def snapshot_files(paths):
    result = []
    for path in sorted(set(Path(p).resolve() for p in paths)):
        result.append(_fingerprint(path))
    return result


def matching_inputs(expected, current):
    """Match every recorded field; a legacy record makes no content assertion."""
    if len(expected) != len(current):
        return False
    indexed = {row['path']: row for row in current}
    if len(indexed) != len(current) or {row['path'] for row in expected} != set(indexed):
        return False
    return all(row['path'] in indexed and all(indexed[row['path']].get(key) == value
               for key, value in row.items()) for row in expected)


def input_identity(run):
    return ('SHA-256 content fingerprints' if run.get('inputs') and
            all(row.get('sha256') for row in run['inputs']) else
            'legacy file size/mtime only; original content identity unverified')


def check_inputs(run, full=True):
    for expected in run["inputs"]:
        path = Path(expected["path"])
        try:
            stat = path.stat()
        except OSError as exc:
            raise ValueError("Input is no longer accessible: " + str(path)) from exc
        if stat.st_size != expected["size"] or stat.st_mtime_ns != expected["mtime_ns"]:
            raise ValueError("Input changed since this draft was created: " + str(path) + ". Create a new draft.")
        if 'sha256' in expected:
            if not isinstance(expected['sha256'], str) or not re.fullmatch(r'[0-9a-f]{64}', expected['sha256']):
                raise ValueError('Input content identity is invalid. Create a new draft: ' + str(path))
            if full and not matching_inputs([expected], [_fingerprint(path)]):
                raise ValueError('Input changed since this draft was created (SHA-256 content mismatch): ' + str(path) + '. Create a new draft.')


def input_layout(output, tool):
    """Record the paths actually consumed by the workflow, including link targets."""
    output = Path(output)
    if any(path.is_symlink() for path in (output, *output.parents)):
        raise ValueError("Staged input directories must not be replaced with links")
    roots = ("raw/illumina", "raw/nanopore") if tool == "hybas" else ("annotation",)
    layout = []
    for rel in roots:
        root = output / rel
        if root.is_symlink() or root.parent.is_symlink() or output.is_symlink():
            raise ValueError("Staged input directories must not be replaced with links")
        if not root.exists():
            continue
        for path in sorted(root.iterdir()):
            used = re.search(r"\.(fastq|fq)(\.gz)?$", path.name, re.I) if tool == "hybas" else (path.suffix in {".fna", ".faa", ".gff"} or path.name.endswith((".evidence.csv", ".interpro.tsv"))) if tool == "micpscope" else path.suffix in {".fna", ".faa", ".gff", ".gbk"}
            if used:
                if not path.is_symlink():
                    raise ValueError("Staged input is no longer its original link: " + str(path))
                layout.append({"path": str(path.relative_to(output)), "target": str(path.resolve())})
    return sorted(layout, key=lambda row: row["path"])


def sample_sheet(sample, tool, output):
    if tool == "hybas":
        return "isolate\n" + sample["id"] + "\n"
    if tool == "micpscope":
        handle = io.StringIO(newline="")
        writer = csv.DictWriter(handle, fieldnames=["sample_id", "proteins", "evidence"], delimiter="\t")
        writer.writeheader()
        evidence = Path(output) / "annotation" / (sample["id"] + ".evidence.csv")
        writer.writerow({"sample_id": sample["id"], "proteins": str(Path(output) / "annotation" / (sample["id"] + ".faa")),
                         "evidence": str(evidence) if evidence.is_file() else ""})
        return handle.getvalue()
    handle = io.StringIO(newline="")
    writer = csv.DictWriter(handle, fieldnames=["sample_id", "isolate_dir", "hybas_dir", "input_mode"], delimiter="\t")
    writer.writeheader()
    hybas_layout = Path(sample["path"]).name == sample["id"]
    writer.writerow({"sample_id": sample["id"], "isolate_dir": str(output),
                     "hybas_dir": sample["path"] if hybas_layout else "",
                     "input_mode": "auto" if hybas_layout else "external"})
    return handle.getvalue()


def check_run_files(run, full=True):
    if run["tool"] == "micpscope":
        from .micp_handoff import database_identity, digest
        cfg = parse_config(run["config"])
        if cfg.get("reference_database_sha256"):
            database_identity(cfg["reference_database"], cfg["reference_database_sha256"])
        for source in run["sample"].get("micp_handoff", {}).get("files", []):
            if digest(source["path"]) != source["sha256"]:
                raise ValueError("HybAs source output changed; create a new GeneScope draft")
    if run.get('run_type') == 'followup':
        from .followup import verify_transition
        verify_transition(run)
    from .variants import verify
    verify(run, full=False)
    from .identification import check_decision
    check_decision(run)
    from .aware_outputs import check_continuation
    check_continuation(run)
    folder = Path(run["folder"])
    if hashlib.sha256((folder / "config.yaml").read_bytes()).hexdigest() != run["config_sha256"]:
        raise ValueError("Saved configuration changed. Create a new draft for changed settings.")
    if run.get("run_type") == "followup":
        check_inputs(run, full=full)
        if input_layout(run["output"], run["tool"]) != run["input_layout"]:
            raise ValueError("Staged screening inputs changed")
        for expected in run["followup_sources"]:
            path = Path(expected["path"])
            if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected["sha256"]:
                raise ValueError("Saved screening prerequisite changed: " + str(path))
        return
    expected_sheet = sample_sheet(run["sample"], run["tool"], run["output"]).encode()
    if (folder / "samples.tsv").read_bytes() != expected_sheet:
        raise ValueError("Saved sample sheet changed. Create a new draft.")
    from .manifest_inputs import verify as verify_manifest
    verify_manifest(run)
    check_inputs(run, full=full)
    expected = run.get("input_layout")
    if expected is None:
        # Older drafts have resolved source identities but no staged-link manifest.
        # Reconstruct only from those identities; never trust the current staged links.
        source = Path(run["sample"]["path"])
        paths = list((source / "raw").glob("*/*")) if run["tool"] == "hybas" else list((source / "annotation").glob("*"))
        recorded = {row["path"] for row in run["inputs"]}
        expected = sorted(({"path": str(p.relative_to(source)), "target": str(p.resolve())}
                           for p in paths if p.is_file() and str(p.resolve()) in recorded), key=lambda row: row["path"])
        if not expected:
            raise ValueError("Cannot verify this older draft's input layout. Create a revised draft.")
    if input_layout(run["output"], run["tool"]) != expected:
        raise ValueError("Staged inputs changed since this draft was created. Create a new draft.")


def current_controller(store, run):
    installed = store.get("installs", run["installation"])
    if not installed or not installed.get("ready") or not installed.get("controller"):
        raise ValueError("The pipeline runner needs setup or repair")
    if installed["tool"] != run["tool"] or installed["version"]["commit"] != run["commit"]:
        raise ValueError("The installation no longer matches this run's source version")
    return installed["controller"]


def dry_run_current(store, run):
    try:
        return bool(run.get("dry_run_ok") and run.get("validated_controller", run["controller"]) == current_controller(store, run))
    except ValueError:
        return False


def current_draft_jobs(run, jobs):
    """Keep earlier attempts in Activity while evaluating the current settings."""
    previous = set(run.get("previous_draft_jobs", ()))
    return [job for job in jobs if job["kind"] == "workflow"
            and job["payload"].get("run_id") == run["id"] and job.get("id") not in previous]


def run_status(run, jobs, checked):
    related = current_draft_jobs(run, jobs)
    for active_status in ("running", "queued"):
        if any(job["status"] == active_status for job in related):
            return active_status
    execution = next((j for j in related if j["payload"].get("action") in {"run", "continue"}), None)
    failures = {"failed", "cancelled", "interrupted"}
    if execution and execution["status"] in failures:
        return execution["status"]
    if related and related[0]["status"] in failures:
        return related[0]["status"]
    if run.get("identification", {}).get("state") == "awaiting_review":
        return "awaiting_review"
    if run.get("aware", {}).get("state") == "complete" and not run.get("completed"):
        return "aware_complete"
    return "completed" if run.get("completed") else "checked" if checked else "draft"


_BASIS_REQUIRED_ANNOTATIONS = ('.fna', '.faa', '.gff')


def basis_annotation_problem(directory, sample_id):
    for extension in _BASIS_REQUIRED_ANNOTATIONS:
        path = Path(directory, 'annotation', sample_id + extension)
        try:
            info = path.stat()
        except FileNotFoundError:
            return f'Missing annotation input: {path}'
        except OSError as exc:
            return f'Cannot inspect annotation input {path}: {exc.strerror}'
        if not stat.S_ISREG(info.st_mode) or not info.st_size:
            return f'BaSIS requires a nonempty annotation file: {path}. Check the HybAs annotation step.'
    return None


def downstream_inputs(sample, tool):
    """Resolve the original annotation and auxiliary files used by a downstream draft."""
    original, sid = Path(sample['path']), sample['id']
    links, inputs = [], []
    if tool == "micpscope":
        for suffix in (".faa", ".evidence.csv", ".gff", ".interpro.tsv", ".fna"):
            source = original / "annotation" / (sid + suffix)
            if suffix == ".fna" and sample.get("micp_handoff"):
                source = original / "work/final/assembly.final.fasta"
            if not source.is_file():
                if suffix != ".faa":
                    continue
                raise ValueError("Missing protein FASTA: " + str(source))
            links.append((sid + suffix, source))
            inputs.append(source)
    else:
        issue = basis_annotation_problem(original, sid)
        if issue:
            raise ValueError(issue)
        for extension in (*_BASIS_REQUIRED_ANNOTATIONS, '.gbk'):
            source = original / 'annotation' / (sid + extension)
            if extension == '.gbk' and not source.is_file():
                continue
            links.append((source.name, source))
            inputs.append(source)
        inputs.extend(p for p in (original / "metadata").glob("*") if p.is_file())
        final = original / "work/final/assembly.final.fasta"
        if final.is_file():
            inputs.append(final)
    return links, inputs


def stage_inputs(sample, tool, destination):
    if sample.get("input_manifest"):
        if tool != "hybas":
            raise ValueError("Manifest samples are HybAs inputs; use completed outputs for downstream pipelines")
        from .manifest_inputs import stage
        return stage(sample, destination)
    original = Path(sample["path"])
    sid = sample["id"]
    inputs = []
    destination.mkdir(parents=True)
    if tool == "hybas":
        (destination / "raw").mkdir()
        modes = {"hybrid": ("illumina", "nanopore"), "ont_only": ("nanopore",), "illumina_only": ("illumina",)}
        for mode in modes[sample["mode"]]:
            source = original / "raw" / mode
            files = sorted(p for p in source.glob("*") if p.is_file() and re.search(r"\.(fastq|fq)(\.gz)?$", p.name, re.I))
            if not files:
                raise ValueError(f"No FASTQ files found in {source}. Expected raw/illumina and/or raw/nanopore.")
            # Link each input file into a new directory; native outputs never point at an original run.
            output = destination / "raw" / mode
            output.mkdir()
            for file in files:
                (output / file.name).symlink_to(file.resolve())
            inputs.extend(files)
    else:
        links, inputs = downstream_inputs(sample, tool)
        output = destination / "annotation"
        output.mkdir()
        for name, source in links:
            (output / name).symlink_to(source.resolve())
    return snapshot_files(inputs)


def tree_digest(folder):
    root = Path(folder)
    ignored = {".git", ".snakemake", "__pycache__"}
    files = []
    for directory, children, names in os.walk(root, followlinks=False):
        # Native state can contain hundreds of thousands of entries. Prune it
        # before descent while retaining the original Path ordering for hashes.
        children[:] = [name for name in children if name not in ignored]
        for name in names:
            path = Path(directory) / name
            if name not in ignored and path.suffix != ".pyc" and path.is_file():
                files.append(path)
    digest = hashlib.sha256()
    for path in sorted(files):
        digest.update(str(path.relative_to(root)).encode() + b"\0")
        digest.update(path.read_bytes())
    return digest.hexdigest()


def bind_paths(cfg, tool, store, installed):
    # Relative user resource paths would otherwise change when making isolated copies.
    cfg = copy.deepcopy(cfg)
    if tool == "micpscope":
        if cfg.get("reference_database"):
            from .micp_handoff import database_identity
            if not (Path(installed["source"]) / "envs/reference-search.yml").is_file():
                raise ValueError("Update GeneScope to enable reference database searches")
            cfg["reference_database"] = str(absolute_path(cfg["reference_database"]))
            cfg["reference_database_sha256"] = database_identity(cfg["reference_database"])
            manifest = json.loads((Path(cfg["reference_database"]) / "reference-manifest.json").read_text())
            if manifest.get("specification", {}).get("schema_version") == "2.0" and not (Path(installed["source"]) / "src/micpscope/application.py").is_file():
                raise ValueError("Update GeneScope to use application schema 2.0 databases")
        else:
            cfg.pop('reference_database_sha256', None)
        return cfg
    if tool == "hybas":
        from .local import host_path
        raw = cfg.get("db_root", "db")
        if Path(str(raw)).expanduser().is_absolute():
            cfg["db_root"] = str(absolute_path(raw))
        elif str(raw) == "db":
            cfg["db_root"] = str(store.home / "resources/hybas/db")
        else:
            raise ValueError("Set db_root to an absolute path to your shared databases")
        kraken = host_path(cfg.get("kraken_db_name", "standard"))
        selected = Path(cfg["db_root"]) / kraken
        if store.channel == "dev" and not selected.resolve().is_relative_to(store.home):
            # An absolute dependency lets neighboring workspaces protect the shared index.
            cfg["kraken_db_name"] = str(selected)
        elif "kraken_db_name" in cfg:
            cfg["kraken_db_name"] = str(kraken)
    else:
        resources = cfg.setdefault("resources", {})
        if not isinstance(resources, dict):
            raise ValueError("resources must be a mapping")
        raw = resources.get("directory", "resources")
        if str(raw) == "resources":
            resources["directory"] = str(store.home / "resources/basis")
        else:
            resources["directory"] = str(absolute_path(raw))
        storage = cfg.get("storage", {})
        if not isinstance(storage, dict):
            raise ValueError("storage must be a mapping")
        if "native_results_directory" in storage:
            storage["native_results_directory"] = str(absolute_path(storage["native_results_directory"]))
        # These keys are sourced from the standalone BaSIS PATH_KEYS contract.
        keys = {"database", "database_manifest", "result", "profiles_dir", "reference_fasta", "reference_metadata",
                "prot_t5_path", "weights_model", "embeddings", "embeddings_manifest", "db_proteins", "metadata",
                "domain_database", "tree_review_registry", "motif_rules", "prosite_snapshot", "placement_registry", "placement_cache_dir"}
        for section in list(cfg.get("modules", {}).values()) + [cfg.get("deep", {})]:
            if isinstance(section, dict):
                for key in keys:
                    if section.get(key):
                        section[key] = str(absolute_path(section[key]))
    return cfg


def prepare_config(store, tool, sample, config_text, memory_mb, installed):
    from .channels import validate_resources
    validate_resources(store, parse_config(config_text))
    cfg = bind_paths(parse_config(config_text), tool, store, installed)
    validate_resources(store, cfg)
    from .compute_memory import policy, require_adapter as require_memory_adapter
    policy({'memory_mb': memory_mb}, cfg)
    require_memory_adapter(store, tool, installed['version']['commit'], cfg, installed['source'])
    from .medaka_review import require_adapter as require_medaka_review_adapter
    require_medaka_review_adapter(store, tool, installed['version']['commit'], cfg, installed['source'])
    if tool == "hybas":
        from .aware_modes import resolve
        cfg = resolve(cfg)
        if cfg.get("aware_mode", "legacy") != "legacy":
            capability = Path(installed["source"]) / "app/aware-outputs.json"
            if not capability.is_file() or json.loads(capability.read_text()).get("modes_interface") != 1:
                raise ValueError("Select a HybAs 10 experimental version supporting AWARE+ modes.")
        from .run_config import uses_auto
        from .manifest_inputs import require_adapter
        if uses_auto(cfg):
            require_adapter(store, tool, installed)

        from . import aware_outputs
        if any(cfg.get(k) for k in ('aware_assembly_continuation', 'aware_assembly_continuation_sha256')):
            raise ValueError('Assembly continuation is managed through AWARE outputs, not draft YAML.')
        if aware_outputs.enabled(cfg) and not aware_outputs.supports(installed['source']):
            raise ValueError('This HybAs version does not support unified AWARE outputs. Select a compatible development version.')
        if sample.get('aware_provenance') and not cfg.get('aware_reclassify_derived', False):
            cfg.update(aware_mode='off', run_kraken=False, kraken_decision_mode='off', kraken_review_before_filtering=False,
                       aware_run_until='assembly', aware_preserve_groups=False, aware_statistics=False)
        from .identification import OPTION, supports
        if OPTION in cfg and not isinstance(cfg[OPTION], bool):
            raise ValueError("Pause after identification must be true or false.")
        if cfg.get(OPTION) and not supports(installed["source"]):
            raise ValueError("This HybAs version does not support identification review. Update the pipeline first.")
        if cfg.get('kraken_review_decision') or cfg.get('kraken_review_decision_sha256'):
            raise ValueError("Identification decisions are managed through Review identification, not draft YAML.")
    return cfg


def freeze_config(cfg, tool, folder, frozen_manifest, cores, memory_mb):
    if tool != "hybas" or cfg.get("threads") != "auto":
        cfg["threads"] = cores
    if tool == "hybas":
        cfg.pop("input_manifest", None)
        if frozen_manifest:
            cfg["input_manifest"] = frozen_manifest["path"]
        cfg.update(base_dir=str(folder / "outputs"), sample_sheet=str(folder / "samples.tsv"), setup_only=False, admin_mode=False, ci_mode=False)
        cfg.pop("isolate", None)
    elif tool == "micpscope":
        cfg.update(output_dir=str(folder / "outputs"), samples=str(folder / "samples.tsv"), memory_mb=memory_mb)
    else:
        cfg.update(bactomics_root=str(folder / "outputs"), samples=str(folder / "samples.tsv"), memory_mb=memory_mb, isolates=[])
        if 'execution' in cfg:
            if not isinstance(cfg['execution'], dict):
                raise ValueError('The execution settings must be a mapping.')
            cfg['execution'].update(cores=cores, memory_mb=memory_mb)
        cfg.pop("isolate", None)
    return yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True)


@mutation
def create_run(store, tool, sample, config_text, cores=4, memory_mb=16000, parent=None, label=None, installation=None, expected_inputs=None, register=True, *, auto_swap=False, delivery_folder=None, sequence_step=None, receipt=None, register_input=False, review_check=None):
    spec = PIPELINES[tool]
    install_id = installation or store.get("settings", "active-" + tool)
    installed = store.get("installs", install_id)
    if not installed or not installed.get("ready") or not supported(tool, installed["version"]["commit"], store):
        raise ValueError("Set up a supported pipeline runner first")
    if installed.get('setup_mode') == 'first_install' and not installed.get('setup_completed'):
        raise ValueError('Finish first-time installation in Install & update before creating a run draft')
    if sample.get("input_manifest"):
        from .manifest_inputs import require_adapter
        require_adapter(store, tool, installed)
    cores, memory_mb = int(cores), int(memory_mb)
    if cores < 1 or memory_mb < 512:
        raise ValueError("Choose at least one core and 512 MB memory")
    submitted = parse_config(config_text)
    policy = submitted.get('bactologix_compute')
    if isinstance(policy, dict) and 'auto_swap' in policy:
        # This preference belongs to future drafts. The saved input and the
        # frozen workflow both record a concrete allowance.
        del policy['auto_swap']
        config_text = yaml.safe_dump(submitted, sort_keys=False, allow_unicode=True)
    if auto_swap:
        from . import compute_memory, swap_adviser
        if tool != 'hybas' or parent is not None:
            raise ValueError('Automatic swap sizing applies to new HybAs drafts.')
        config_text = compute_memory.with_swap(config_text, 0)
    cfg = prepare_config(store, tool, sample, config_text, memory_mb, installed)
    rid = identifier("run")
    folder = store.home / "runs" / rid
    if auto_swap:
        candidate = {'tool': tool, 'folder': str(folder), 'output': str(folder / 'outputs' / sample['id']),
                     'controller': installed['controller'], 'rule_cache': installed.get('rule_cache') or str(store.home / 'envs' / tool),
                     'commit': installed['version']['commit'], 'config': yaml.safe_dump(cfg, sort_keys=False)}
        recommendation = swap_adviser.recommend(store, tool, memory_mb, draft_run=candidate)
        if recommendation['state'] == 'not_needed':
            amount = 0
        elif recommendation['can_apply']:
            amount = recommendation['proposal']['swap_mb']
        else:
            raise ValueError(' '.join([recommendation['message'], *recommendation.get('problems', [])]))
        cfg.setdefault('bactologix_compute', {})['swap_mb'] = amount
        config_text = compute_memory.with_swap(config_text, amount)
        compute_memory.require_adapter(store, tool, candidate['commit'], cfg, installed['source'])
    folder.mkdir()
    try:
        source = Path(installed["source"])
        actual_commit = subprocess.check_output(["git", "-C", str(source), "rev-parse", "HEAD"], text=True).strip()
        dirty = subprocess.check_output(["git", "-C", str(source), "status", "--porcelain"], text=True).strip()
        if actual_commit != installed["version"]["commit"] or dirty:
            raise ValueError("Installed source changed. Use a clean source installation.")
        shutil.copytree(source, folder / "workflow", ignore=shutil.ignore_patterns(".git", ".snakemake", "__pycache__", "*.pyc"))
        output = folder / "outputs" / sample["id"]
        inputs = stage_inputs(sample, tool, output)
        if expected_inputs is not None and not matching_inputs(expected_inputs, inputs):
            raise ValueError("Original inputs differ from the parent run. Register changed data as a new run, not a comparison variant.")
        frozen_manifest = None
        if sample.get("input_manifest"):
            from .manifest_inputs import freeze
            frozen_manifest = freeze(sample, folder)
        text = freeze_config(cfg, tool, folder, frozen_manifest, cores, memory_mb)
        (folder / "samples.tsv").write_bytes(sample_sheet(sample, tool, output).encode())
        (folder / "config.yaml").write_text(text)
        (folder / "submitted.yaml").write_text(config_text)
        run = {"id": rid, "tool": tool, "sample": copy.deepcopy(sample), "folder": str(folder), "output": str(output),
               "installation": install_id, "controller": installed["controller"], "commit": installed["version"]["commit"],
               "rule_cache": installed.get("rule_cache") or str(store.home / "envs" / tool),
               "config": text, "submitted": config_text, "config_sha256": hashlib.sha256(text.encode()).hexdigest(),
               "workflow_sha256": tree_digest(folder / "workflow"), "inputs": inputs, "input_layout": input_layout(output, tool), "cores": cores, "memory_mb": memory_mb,
               "parent": parent, "label": label or sample["id"], "created": now(), "dry_run_ok": False,
               "bactologix_version": __version__, "application_channel": store.channel,
               "experimental": tool == "hybas" and (Path(installed["source"]) / "app/aware-outputs.json").is_file(),
               "reuse": "input-files-only; workflow outputs are independent"}
        if sequence_step:
            run["sequence_step"] = sequence_step
        if delivery_folder:
            run["delivery_folder"] = delivery_folder
        if frozen_manifest:
            run["frozen_manifest"] = frozen_manifest
        (folder / "bactologix-run.json").write_text(json.dumps(run, indent=2) + "\n")
        if register:
            if receipt or register_input:
                store.register_runs([run], receipt=receipt, sample=sample if register_input else None, review_check=review_check)
            else:
                store.register_run(run)
        return run
    except BaseException:
        shutil.rmtree(folder)
        raise


@mutation
def clone_runs(store, parent_id, aware_free=False, strategies=None):
    parent = store.get("runs", parent_id)
    if not parent or parent["tool"] != "hybas":
        raise ValueError("Choose a HybAs AWARE parent run")
    check_run_files(parent)
    cfg = parse_config(parent["submitted"])
    if aware_free:
        cfg.update(kraken_decision_mode="off", run_kraken=False, require_target_taxid_for_kraken=False)
    created = []
    for strategy in strategies or [cfg.get("polish_mode", "tripolish")]:
        if strategy not in {"none", "racon", "medaka", "tripolish"}:
            raise ValueError("Unsupported polishing strategy")
        if parent["sample"]["mode"] == "illumina_only" and strategy not in {"none", "tripolish"}:
            raise ValueError("Illumina-only variants support Baseline or Polypolish (the native tripolish route)")
        cfg["polish_mode"] = strategy
        label = parent["sample"]["id"] + (" · AWARE-free" if aware_free else " · clone") + " · " + strategy
        created.append(create_run(store, "hybas", parent["sample"], yaml.safe_dump(cfg, sort_keys=False),
                                  parent["cores"], parent["memory_mb"], parent_id, label, parent["installation"], expected_inputs=parent["inputs"]))
    return created


def validate_launch(store, rid, action, check_busy=True, *, check_memory_capacity=True,
                    full_inputs=True, write_warning=None):
    if action not in {"dry-run", "prepare", "run", "check-environments", "continue"}:
        raise ValueError("Unsupported workflow action")
    run = store.get("runs", rid)
    if not run:
        raise ValueError("Unknown run")
    if store.get("run_visibility", rid, {}).get("archived"):
        raise ValueError("Restore this run from Archived before starting a job.")
    if check_busy:
        with store.connect() as db:
            if rid in _active_run_ids(db):
                raise ValueError("This run already has a queued or active job")
    current_controller(store, run)
    from .release_contract import preflight
    from .compute_memory import require_adapter as require_memory_adapter
    from .medaka_review import require_adapter as require_medaka_review_adapter
    config, source = parse_config(run['config']), Path(run['folder']) / 'workflow'
    if not require_memory_adapter(store, run['tool'], run['commit'], config, source):
        preflight(store, run["tool"], run["commit"], source)
    require_medaka_review_adapter(store, run['tool'], run['commit'], config, source)
    if not supported(run["tool"], run["commit"], store):
        raise ValueError("This source version has no reviewed execution adapter")
    if action == "continue" and not (run.get("identification", {}).get("decision_path") or run.get("aware", {}).get("continuation_path")):
        raise ValueError("Review and finalize the target before continuing.")
    if action == "run" and run.get("identification", {}).get("state") == "awaiting_review":
        raise ValueError("Awaiting researcher review. Open Review identification to choose the target.")
    if action not in {"dry-run", "continue"} and not dry_run_current(store, run):
        raise ValueError("A successful native dry-run with the current runner is required before preparing tools or running")
    check_run_files(run, full=full_inputs)
    from .preflight import assert_launch, log_kraken_warnings
    info = assert_launch(run, "run" if action == "continue" else action, store=store,
                         check_memory_capacity=check_memory_capacity)
    if write_warning is not None and action in {"run", "continue"}:
        log_kraken_warnings(write_warning, run, info)
    return run


def command(store, run, action):
    from .engine import find_conda
    from .compute_memory import policy, require_adapter as require_memory_adapter
    require_memory_adapter(store, run['tool'], run['commit'], parse_config(run['config']), Path(run['folder']) / 'workflow')
    conda = find_conda(store)
    if not conda:
        raise ValueError("Conda is missing")
    folder = Path(run["folder"])
    entry = run.get("variant_entry") or ("Followup.smk" if run.get("run_type") == "followup" else PIPELINES[run["tool"]]["snakefile"])
    directory, bootstrap = folder / 'workflow', False
    if run.get('run_type') == 'followup':
        from .followup import execution_directory, needs_provenance_bootstrap
        directory = execution_directory(store, run)
        bootstrap = needs_provenance_bootstrap(directory, run)
    argv = [conda, "run", "--no-capture-output", "-p", current_controller(store, run), "snakemake",
            "--snakefile", str(folder / "workflow" / entry),
            "--directory", str(directory), "--configfile", str(folder / "config.yaml"),
            "--cores", str(run["cores"]), "--resources", "mem_mb=" + str(policy(run)['scheduler_mb']), "kraken_jobs=1",
            "--use-conda", "--conda-prefix", run.get("rule_cache") or str(store.home / "envs" / run["tool"]),
            "--rerun-incomplete", "--keep-incomplete", "--notemp"]
    if run.get("variant_entry"):
        argv.append("all")
    if action == "dry-run":
        argv.append("--dry-run")
    elif action == "check-environments":
        argv.append("--list-conda-envs")
    elif action == "prepare":
        argv.append("--conda-create-envs-only")
    elif action == "run":
        pos = argv.index('snakemake')
        argv[pos:pos] = ['python', str(DATA / 'run_existing.py')]
    if run["tool"] == "hybas" and parse_config(run["config"]).get("aware_mode") == "auto" and action in {"prepare", "check-environments"}:
        # Auto checkpoints discover the downstream DAG after taxonomy; prepare all configured environments up front.
        argv.extend(["all", "setup_envs"])
    from .identification import arguments
    decision_args = arguments(run)
    from .aware_outputs import arguments as aware_arguments
    extra = aware_arguments(run)
    if extra:
        decision_args = decision_args + extra if decision_args else ['--config', *extra]
    argv.extend(decision_args)
    if bootstrap:
        argv.extend(['--forcerun', 'capture_followup_review'])
    return argv


def execute_workflow(ctx):
    payload, store = dict(ctx.job["payload"]), ctx.store
    run = validate_launch(store, payload["run_id"], payload["action"], check_busy=False, write_warning=ctx.write)
    if payload.get('preflight_chain'):
        from .run_preflight_chain import check_stage
        check_stage(store, run, ctx.job)
    from .variants import verify
    from .aware_outputs import verify_sample
    verify_sample(run["sample"])
    verify(run)  # Full hashes at execution, not on every UI readiness refresh.
    if tree_digest(Path(run["folder"]) / "workflow") != run["workflow_sha256"]:
        raise ValueError("The run's workflow source changed; create a new draft")
    if payload["action"] == "check-environments":
        from .readiness import check_environments
        check_environments(ctx, run)
        if payload.get('preflight_chain'):
            from .run_preflight_chain import require_available
            require_available(store, run, ctx.job['id'])
        return
    if payload["action"] == "continue":
        ctx.write("Validating the saved AWARE decisions and continuation plan")
        run['dry_run_ok'] = False
        store.put('runs', run['id'], run)
        ctx.command(command(store, run, 'dry-run'), cwd=Path(run['folder']) / 'workflow')
        run.update(dry_run_ok=True, validated=now(), validated_controller=current_controller(store, run))
        store.put('runs', run['id'], run)
        from .readiness import check_environments
        check_environments(ctx, run)
        from .readiness import environment_state
        receipt = store.get('run_environment_checks', run['id'], {})
        missing = [r['name'] for r in receipt.get('rows', []) if environment_state(r) != 'Available']
        if missing:
            raise ValueError('Continuation needs tool environments: ' + ', '.join(missing) + '. Use Install environments, then Continue run.')
        payload['action'] = 'run'
    ctx.write("Run " + run["id"] + " · source " + run["commit"])
    from .compute_memory import summary as memory_summary
    ctx.write('Compute policy: ' + memory_summary(run))
    ctx.write('Input identity: ' + input_identity(run) + '. Content fingerprints, where recorded, were rechecked before launch.')
    if payload['action'] == 'run':
        ctx.write('Environment policy: reuse matching installed environments only; automatic installation and repair are disabled.')
        from .output_retention import preserve
        preserve(ctx, run)  # Stop on preservation failure before replacing any output.
    if payload["action"] == "dry-run":
        run["dry_run_ok"] = False
    elif payload["action"] == "run":
        if run.get("completed"):
            run["previous_completed"] = run.pop("completed")
        if run.get("run_type") == "followup":
            store.put("followup_output_owner", run["parent"], run["id"])
    run["last_controller"] = current_controller(store, run)
    store.put("runs", run["id"], run)
    from . import results
    results.observe(ctx, run, 'before')
    runtime, invocation_succeeded = None, False
    try:
        from .hardware import workflow_environment
        extra_env = workflow_environment(parse_config(run['config']))
        ctx.write('GPU policy: ' + ('CPU only (CUDA devices hidden)' if extra_env else 'Native tool settings; existing CUDA visibility preserved'))
        if payload['action'] == 'prepare':
            from .maintenance import browser_preparation_env
            browser_env = browser_preparation_env(store, run['tool'], run['commit'],
                                                   Path(run['folder']) / 'workflow', 'prepare')
            extra_env = dict(extra_env or {}, **browser_env)
            if browser_env['HYBAS_PREPARE_BROWSER'] == '1':
                ctx.write('Selected environment preparation may download a missing NanoPlot rendering browser; checks and normal runs do not download it.')
        if payload['action'] == 'run':
            try:
                from . import methods_runtime
                runtime = methods_runtime.prepare(store, run, ctx.job)
                extra_env = dict(extra_env or {}, **runtime['environment'])
            except Exception as exc:
                ctx.write('Controller runtime observation unavailable: ' + str(exc))
        kwargs = {"extra_env": extra_env} if extra_env else {}
        ctx.command(command(store, run, payload["action"]), cwd=Path(run["folder"]) / "workflow", **kwargs)
        invocation_succeeded = True
    finally:
        results.observe(ctx, run, 'after')
        if runtime is not None:
            try:
                methods_runtime.finish(store, run, ctx.job['id'], runtime, succeeded=invocation_succeeded)
            except Exception as exc:
                ctx.write('Controller runtime observation unavailable: ' + str(exc))
    run["last_action"] = payload["action"]
    if payload["action"] == "dry-run":
        run["dry_run_ok"] = True
        run["validated"] = now()
        run["validated_controller"] = run["last_controller"]
    elif payload["action"] == "run":
        from . import identification
        if identification.enabled(run) and not run.get('identification', {}).get('decision_path') and identification.waiting(run):
            identification.capture(run, ctx.job['id'])
            store.put('runs', run['id'], run)
            ctx.write('Identification complete. Awaiting researcher review; no filtering or assembly was started.')
            return
        from . import aware_outputs
        cfg = parse_config(run['config'])
        if run['tool'] == 'hybas' and aware_outputs.enabled(cfg):
            aware_outputs.capture(run, ctx.job['id'])
            if cfg.get('aware_run_until') == 'aware' and not run['aware'].get('continuation_path'):
                store.put('runs', run['id'], run)
                ctx.write('AWARE complete. Outputs are ready for inspection, derived samples, or continuation to assembly.')
                return
            run['aware']['state'] = 'assembled'
        run["completed"] = now()
        if run.get('identification'):
            run['identification']['state'] = 'completed'
        from . import methods
        try:
            methods.capture(store, run, ctx.job['id'])
        except Exception as exc:
            # Export metadata must never turn a successful workflow into a failed job.
            ctx.write('Methods metadata could not be captured: ' + str(exc))
    store.put("runs", run["id"], run)
    if payload["action"] == "run" and run.get("delivery_folder"):
        ctx.completed_delivery_run = run["id"]


def report_candidates(store, run, *, followup_owners=None):
    def followup_owner(rid):
        if followup_owners is None:
            return store.get("followup_output_owner", rid)
        return followup_owners.get(rid)

    if run["tool"] == "micpscope":
        return [("GeneScope report", "micpscope/report.html")]
    if run.get("run_type") == "followup":
        owned = followup_owner(run["parent"]) == run["id"]
        entries = [("Follow-up report", "safety/deepsafe-report/report.html")] if owned else []
    else:
        entries = [("MultiQC", "reports/multiqc/multiqc_report.html")]
        if run["tool"] == "basis":
            entries.append(("Safety report", "safety/report.html"))
        if run["tool"] == "hybas" and parse_config(run["config"]).get("kraken_review_before_filtering"):
            entries.insert(0, ("Identification review", "reports/identification/report.html"))
        if run["tool"] == "hybas" and (Path(run["output"]) / "reports/hybas/report.html").is_file():
            entries.insert(0, ("HybAs AWARE report", "reports/hybas/report.html"))
        if run["tool"] == "basis" and not followup_owner(run["id"]):
            entries.append(("Follow-up report", "safety/deepsafe-report/report.html"))
    if run["tool"] == "hybas" and run.get("run_type") != "followup":
        entries.append(("AWARE outputs", "reports/aware/report.html"))
        entries.append(("HybAs research report", "reports/hybas_research/hybas_report.html"))
        entries.append(("Polishing trajectory", "reports/polishing_trajectory/index.html"))
        entries.append(("Polishing validation", "reports/polishing_validation/index.html"))
    return entries


def reports(store):
    result = []
    jobs = store.jobs()
    for run in store.all("runs"):
        output = Path(run["output"])
        entries = report_candidates(store, run)
        for name, rel in entries:
            path = output / rel
            if path.is_file() and path.stat().st_size:
                result.append({"id": run["id"] + "-" + name, "name": name, "path": str(path.resolve()), "run": run["id"], "sample": run["sample"]["id"],
                               "run_status": run_status(run, jobs, dry_run_current(store, run))})
    for item in store.all("reports"):
        if Path(item["path"]).is_file():
            result.append(item)
    for item in store.all("smoke"):
        if Path(item["report"]).is_file():
            result.append({"id": item["id"], "name": "Live test report", "path": item["report"], "run": item["id"], "sample": "Software smoke test"})
    return result
