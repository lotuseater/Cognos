#!/usr/bin/env python3
"""Package saved study evidence without vendoring models or full upstream clones."""
from __future__ import annotations
import argparse
import gzip
import hashlib
import io
import json
from pathlib import Path
import tarfile


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--workspace",required=True,type=Path)
    p.add_argument("--study",choices=["expansion","workflows"],required=True)
    p.add_argument("--output",required=True,type=Path)
    args=p.parse_args()
    work=args.workspace.resolve();out=args.output.resolve();out.mkdir(parents=True,exist_ok=True)
    selected={}
    source_manifest=Path(__file__).resolve().parents[1]/'tests/fixtures/codex_agent_tasks/source_manifest.json'
    upstream_hashes={x['sha256'] for x in json.loads(source_manifest.read_text())['files']}
    excluded_upstream_copies=[]

    def add(path):
        if not path.exists():raise SystemExit("Required evidence absent: "+str(path))
        paths=[path] if path.is_file() else sorted(path.rglob('*'))
        for f in paths:
            if not f.is_file() or f.is_symlink() or any(x in f.parts for x in ('.git','__pycache__','.pytest_cache')) or f.suffix in {'.pyc','.o','.so','.gguf'}:
                continue
            if f.suffix == '.py' and f.stat().st_size >= 256 and sha(f) in upstream_hashes:
                excluded_upstream_copies.append(f.relative_to(work).as_posix())
                continue
            selected[f.relative_to(work).as_posix()]=f

    if args.study=="expansion":
        for name in ["cognos-expanded-feedback-1p5b","cognos-expanded-feedback-7b",
                     "cognos-expanded-feedback-metrics-1p5b","cognos-expanded-feedback-metrics-7b",
                     "cognos-expanded-feedback-preflight","cognos-qwen-metrics-runtime-probe",
                     "cognos-expanded-feedback-metrics-protocol.json",
                     "cognos-codex-agent-assessment","cognos-codex-agent-metrics-assessment",
                     "cognos-codex-metrics-control","cognos-codex-agent-metrics-logs",
                     "codex-observed-tool-preflight-v3"]:
            add(work/name)
        for rootname in ["cognos-codex-agent-trials","cognos-codex-agent-metrics-trials"]:
            root=work/rootname
            add(root/"preparation_receipt.json")
            for condition in ['baseline','graphify','serena','contracts']:
                add(root/condition/"FINAL.json")
                for folder in sorted((root/condition).glob('*/_benchmark/work')):
                    add(folder)
        for name in ['codex-usage-probe.jsonl','codex-usage-probe.stderr.txt',
                     'codex-usage-probe-writable-state.jsonl','codex-usage-probe-writable-state.stderr.txt']:
            if (work/name).is_file():add(work/name)
    else:
        for name in ["cognos-codex-workflow-control","cognos-codex-workflow-logs",
                     "cognos-codex-workflow-assessment","cognos-workflow-freeze-readiness.json",
                     "cognos-workflow-independent-fixture-review.json",
                     "cognos-workflow-independent-fixture-review_v2.json",
                     "cognos-workflow-r4-check-hardening.json"]:
            add(work/name)
        root=work/'cognos-codex-workflow-trials'
        for folder in sorted(root.glob('*/*/*/_benchmark/work')):add(folder)
        for f in sorted(root.glob('*/*/FINAL.json')):add(f)
        # New authored source only: preserve measured ancillary drafts as well.
        for folder in sorted((root/'cognos_independent_review/shared_draft').glob('*/project')):add(folder)
        for f in sorted(root.glob('*/*/*/_benchmark/handoff.txt')):add(f)
        quality=work/'cognos-codex-quality-review'
        if quality.exists():
            # Blind source copies can include complete modified upstream modules.
            # Archive review outputs/reproducers, not those duplicate source trees.
            for reviewer in ['reviewer_a','reviewer_b']:
                add(quality/reviewer/'review.json')
                add(quality/reviewer/'config.json')
                add(quality/reviewer/'COMMON.md')
                add(quality/reviewer/'work')
            add(work/'cognos-codex-quality-control')
            synthesis=work/'cognos-codex-quality-synthesis'/'work'
            if synthesis.exists():add(synthesis)
    inventory={name:{"sha256":sha(path),"bytes":path.stat().st_size} for name,path in sorted(selected.items())}
    manifest={"schema_version":1,"study":args.study,"entries":inventory,
              "excluded":"Model weights, dependency binaries, full upstream Wizard checkout, Git internals and bytecode",
              "excluded_complete_upstream_file_copies":sorted(excluded_upstream_copies),
              "token_scope":"Qwen repeat CLI counters are native evaluated/generated counts; Codex journals are explicitly labeled observable text-volume proxies"}
    archive_path=out/'evidence.tar.gz'
    with archive_path.open('wb') as raw, gzip.GzipFile(filename='',mode='wb',fileobj=raw,mtime=0,compresslevel=9) as compressed, tarfile.open(mode='w',fileobj=compressed) as archive:
        for name,path in sorted(selected.items()):
            data=path.read_bytes();info=tarfile.TarInfo(name);info.size=len(data);info.mode=0o644
            archive.addfile(info,io.BytesIO(data))
        data=(json.dumps(manifest,indent=2)+'\n').encode();info=tarfile.TarInfo('EVIDENCE_MANIFEST.json');info.size=len(data);info.mode=0o644
        archive.addfile(info,io.BytesIO(data))
    with tarfile.open(archive_path,'r:gz') as archive:
        for name,item in inventory.items():
            assert hashlib.sha256(archive.extractfile(name).read()).hexdigest()==item['sha256']
    result={"study":args.study,"archive":"evidence.tar.gz","archive_sha256":sha(archive_path),
            "archive_bytes":archive_path.stat().st_size,"files":len(inventory),
            "uncompressed_source_bytes":sum(x['bytes'] for x in inventory.values()),
            "all_archive_entries_verified":True}
    (out/'archive_manifest.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result))


if __name__=='__main__':main()
