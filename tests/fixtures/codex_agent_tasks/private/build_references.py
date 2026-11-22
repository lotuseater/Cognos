"""Author-only deterministic reference patches. Never copy into solver workspaces."""
from __future__ import annotations
import ast
import difflib
import json
import pathlib
import shutil

ROOT=pathlib.Path(__file__).resolve().parent.parent
MANIFEST=json.loads((ROOT/"source_manifest.json").read_text())
SOURCE=pathlib.Path(MANIFEST["snapshot_root"])
OUT=SOURCE.parent.parent/"cognos-codex-agent-references"

def replace_function(source,name,replacement):
    node=next(x for x in ast.parse(source).body if isinstance(x,(ast.FunctionDef,ast.AsyncFunctionDef)) and x.name==name)
    lines=source.splitlines(keepends=True)
    return "".join(lines[:node.lineno-1])+replacement.rstrip()+"\n"+"".join(lines[node.end_lineno:])

def save_task(task,changes):
    dest=OUT/task
    if dest.exists():shutil.rmtree(dest)
    shutil.copytree(SOURCE,dest,ignore=shutil.ignore_patterns("__pycache__","*.pyc"))
    patches=[]
    for rel,text in changes.items():
        p=dest/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(text)
        old=(SOURCE/rel).read_text() if (SOURCE/rel).exists() else ""
        patches.append("".join(difflib.unified_diff(old.splitlines(keepends=True),text.splitlines(keepends=True),fromfile="a/"+rel if old else "/dev/null",tofile="b/"+rel)))
    patchdir=ROOT/"private"/"reference_patches";patchdir.mkdir(exist_ok=True)
    (patchdir/(task+".patch")).write_text("".join(patches))
    return dest

helper='''"""Lightweight terminal-message extraction for standard Python tracebacks."""
import re

_FRAME = re.compile(r'File "([^"]+)", line (\\d+)')
_TERMINAL = re.compile(r'(?:[A-Za-z_][A-Za-z0-9_]*(?:\\.[A-Za-z_][A-Za-z0-9_]*)*:\\s*.*|KeyboardInterrupt|SystemExit|GeneratorExit)')

def python_traceback_entries(output):
    entries = []
    pending = []
    active = False
    def flush(message):
        for file, line in pending:
            entries.append({"file": file, "line": line, "severity": "error", "message": message})
        pending.clear()
    for text in output.splitlines():
        if text == "Traceback (most recent call last):":
            flush("Python traceback")
            active = True
            continue
        frames = list(_FRAME.finditer(text))
        if frames:
            for match in frames:
                frame = (match.group(1), int(match.group(2)))
                if active:
                    pending.append(frame)
                else:
                    entries.append({"file": frame[0], "line": frame[1], "severity": "error", "message": "Python traceback"})
            continue
        if active and text and not text[0].isspace() and _TERMINAL.fullmatch(text.strip()):
            flush(text.strip())
            active = False
    flush("Python traceback")
    return entries
'''
hook=(SOURCE/"src/mcp/error_triage_hook.py").read_text()
hook=hook.replace('    for kind, pattern in _ERROR_PATTERNS:\n','    from traceback_messages import python_traceback_entries\n    for kind, pattern in _ERROR_PATTERNS:\n        if kind == "py":\n            errors.extend(python_traceback_entries(output))\n            continue\n')
hook=hook.replace('key = (e.get("file"), e.get("line"), e.get("message", "")[:50])','key = tuple(sorted(e.items()))')
server=(SOURCE/"src/mcp/wizard_mcp_server.py").read_text()
start=server.index('    # Python traceback: File "xxx", line N',server.index("def _parse_errors_from_output"))
end=server.index('    # pytest:',start)
server=server[:start]+'    # Preserve terminal exceptions for each standard traceback block.\n    from traceback_messages import python_traceback_entries\n    errors.extend(python_traceback_entries(output))\n\n'+server[end:]
parse=next(x for x in ast.parse(server).body if isinstance(x,ast.FunctionDef) and x.name=="_parse_errors_from_output")
lines=server.splitlines(keepends=True);piece="".join(lines[parse.lineno-1:parse.end_lineno]).replace('key = (e.get("file"), e.get("line"), e.get("message", "")[:50])','key = tuple(sorted(e.items()))')
server="".join(lines[:parse.lineno-1])+piece+"".join(lines[parse.end_lineno:])
save_task("traceback_terminal_messages",{"src/mcp/error_triage_hook.py":hook,"src/mcp/wizard_mcp_server.py":server,"src/mcp/traceback_messages.py":helper})

syntax=(SOURCE/"src/mcp/syntax_check_hook.py").read_text()
main='''def main():
    try:
        event = json.load(sys.stdin)
    except Exception:
        sys.exit(0)
    if event.get("tool_name", "") not in ("Edit", "Write", "MultiEdit"):
        sys.exit(0)
    tool_input = event.get("tool_input", {})
    if not isinstance(tool_input, dict):
        sys.exit(0)
    raw_items = [tool_input]
    if isinstance(tool_input.get("edits"), list):
        raw_items.extend(tool_input["edits"])
    cwd = event.get("cwd")
    base = cwd if isinstance(cwd, str) and cwd else os.getcwd()
    paths, seen = [], set()
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        candidate = ""
        for key in ("file_path", "path"):
            value = item.get(key)
            if isinstance(value, str) and value:
                candidate = value
                break
        if not candidate:
            continue
        path = os.path.realpath(candidate if os.path.isabs(candidate) else os.path.join(base, candidate))
        if path not in seen:
            seen.add(path)
            paths.append(path)
    sections = []
    for file_path in paths:
        ext = os.path.splitext(file_path)[1].lower()
        if ext not in (".py", ".json", ".yaml", ".yml", ".toml"):
            continue
        try:
            if os.path.getsize(file_path) > 200_000:
                continue
        except OSError:
            continue
        if ext == ".py":
            errors = _check_python(file_path)
        elif ext == ".json":
            errors = _check_json(file_path)
        elif ext in (".yaml", ".yml"):
            errors = _check_yaml(file_path)
        else:
            errors = _check_toml(file_path)
        if not errors:
            continue
        msg = "\\n".join(errors)
        sections.append(f"<syntax-check>\\nERROR in {os.path.basename(file_path)}:\\n{msg}\\nFix this before proceeding.\\n</syntax-check>")
        try:
            wizard_dir = os.path.dirname(os.path.abspath(__file__))
            if wizard_dir not in sys.path:
                sys.path.insert(0, wizard_dir)
            import wizard_db as db
            db.save_memory(title=f"Syntax error: {os.path.basename(file_path)}: {errors[0][:50]}",
                           content=f"File: {file_path}\\n{msg}",memory_type="episodic",
                           importance=0.6,source="syntax_check_hook")
        except Exception:
            pass
    if sections:
        print(json.dumps({"additionalContext": "\\n".join(sections)}))
    sys.exit(0)
'''
syntax=replace_function(syntax,"main",main)
save_task("syntax_multiedit_paths",{"src/mcp/syntax_check_hook.py":syntax})

prefetch=(SOURCE/"src/mcp/grep_prefetch_hook.py").read_text()
prefetch=prefetch.replace('        if p in seen:\n','        p = os.path.realpath(p)\n        if p in seen:\n',1)
prefetch=prefetch.replace('    for path in paths[:MAX_FILES]:\n','    for path in paths:\n        if len(blocks) >= MAX_FILES:\n            break\n',1)
save_task("prefetch_canonical_budget",{"src/mcp/grep_prefetch_hook.py":prefetch})

digest=(SOURCE/"scripts/run_with_digest.py").read_text()
digest=digest.replace('    signals: list[str] = []\n','    signals: list[str] = []\n    candidates: dict[str, tuple[int, int]] = {}\n',1)
old='''                if collapsed and collapsed not in signals and len(signals) < max_signals:
                    signals.append(collapsed)
'''
new='''                if collapsed and collapsed not in candidates:
                    rank = (0 if flags["errors"] or flags["failures"] else
                            1 if flags["warnings"] else 2 if flags["passes"] else 3)
                    candidates[collapsed] = (rank, line_count)
'''
assert old in digest;digest=digest.replace(old,new,1)
needle='''    return {
        "path": str(path),
        "exists": True,
'''
assert needle in digest;digest=digest.replace(needle,'''    signals = sorted(candidates, key=lambda line: candidates[line])[:max(0, max_signals)]

'''+needle,1)
save_task("digest_severity_budget",{"scripts/run_with_digest.py":digest})

selection=(SOURCE/"src/mcp/smart_test_select.py").read_text()
selection=replace_function(selection,"_normalize_path",'''def _normalize_path(p: str) -> str:
    return "/".join(part for part in p.replace("\\\\", "/").split("/") if part and part != ".")
''')
selection=replace_function(selection,"select_tests",'''def select_tests(
    project_path: str,
    changed_files: list[str] | None = None,
    base_ref: str = "HEAD",
    map_path: str | None = None,
) -> dict:
    if changed_files is None:
        changed_files = _get_changed_files(project_path, base_ref)
    representatives = {}
    for original in changed_files:
        representatives.setdefault(_normalize_path(original), original)
    if not representatives:
        return {"status": "no_changes", "tests": [], "confidence": 1.0,
                "message": "No changed files detected."}
    normalized_map = {}
    for source, targets in _load_test_map(map_path).items():
        bucket = normalized_map.setdefault(_normalize_path(source), [])
        for target in targets:
            normalized = _normalize_path(target)
            if normalized not in bucket:
                bucket.append(normalized)
    selected = {}
    unmapped = []
    for normalized, original in representatives.items():
        targets = list(normalized_map.get(normalized, []))
        parts = normalized.split("/")
        basename = parts[-1]
        stem = os.path.splitext(basename)[0]
        is_test = any(part in ("test", "tests") for part in parts) or basename.startswith("test_") or stem.endswith("_test")
        if is_test and normalized not in targets:
            targets.append(normalized)
        if not targets:
            unmapped.append(original)
        for target in targets:
            sources = selected.setdefault(target, [])
            if original not in sources:
                sources.append(original)
    changed = list(representatives.values())
    total = len(changed)
    test_list = [{"test_file": target, "triggered_by": sources}
                 for target, sources in sorted(selected.items())]
    return {"status":"ok","tests":test_list,"test_count":len(test_list),
            "changed_files":changed,"unmapped_files":unmapped,
            "confidence":round((total-len(unmapped))/total,2),
            "message":f"{len(test_list)} tests selected for {total} changed files ({len(unmapped)} unmapped)."}
''')
save_task("test_selection_identity",{"src/mcp/smart_test_select.py":selection})

dedup=(SOURCE/"src/mcp/hooks/hook_output_dedup.py").read_text()
helper2='''def _scoped_cache(cache: dict) -> dict:
    if not isinstance(cache, dict):
        raise ValueError("invalid dedup cache")
    result = {}
    for old_key, value in cache.items():
        if not isinstance(value, dict):
            raise ValueError("invalid dedup record")
        if isinstance(value.get("hook_name"), str) and isinstance(value.get("scope"), str):
            hook, scope = value["hook_name"], value["scope"]
        else:
            hook, scope = old_key, ""
        key = json.dumps([hook, scope], ensure_ascii=False, separators=(",", ":"))
        result[key] = dict(value, hook_name=hook, scope=scope)
    return result


'''
dedup=dedup.replace("def should_emit(",helper2+"def should_emit(",1)
dedup=replace_function(dedup,"should_emit",'''def should_emit(hook_name: str, content: str,
                ttl_seconds: float = DEFAULT_TTL_SECONDS, *, scope: str = "") -> bool:
    if _disabled() or not content:
        return True
    try:
        cache = _scoped_cache(_load())
        key = json.dumps([hook_name, scope], ensure_ascii=False, separators=(",", ":"))
        prev = cache.get(key) or {}
        now = time.time()
        new_sha = _sha8(content)
        age = now - prev.get("ts", 0)
        if prev.get("sha8") == new_sha and ttl_seconds > 0 and 0 <= age <= ttl_seconds:
            return False
        cache[key] = {"hook_name":hook_name,"scope":scope,"sha8":new_sha,
                      "ts":now,"content_len":len(content)}
        _save(cache)
        return True
    except Exception:
        return True
''')
dedup=replace_function(dedup,"reset",'''def reset(hook_name: str | None = None, *, scope: str | None = None) -> None:
    try:
        if hook_name is None and scope is None:
            try:
                _CACHE_PATH.unlink()
            except FileNotFoundError:
                pass
            return
        cache = _scoped_cache(_load())
        kept = {key:value for key,value in cache.items()
                if not ((hook_name is None or value["hook_name"] == hook_name)
                        and (scope is None or value["scope"] == scope))}
        _save(kept)
    except Exception:
        pass
''')
save_task("scoped_hook_dedup",{"src/mcp/hooks/hook_output_dedup.py":dedup})
print(json.dumps({"reference_root":str(OUT),"tasks":[p.name for p in sorted(OUT.iterdir())]},indent=2))
