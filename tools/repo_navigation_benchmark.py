#!/usr/bin/env python3
"""Frozen miniature-repository retrieval study with real local Qwen inference.

The lexical arm is import-aware exact-word ripgrep with bounded line windows.
The relationship arm is a local Python AST definition/import/call traversal,
inspired by Graphify's mechanism; it is NOT the Graphify service. The Serena arm
uses the same declared traversal policy, but every definition body comes from
an actual, recorded Serena/Pyright response. Qwen does not choose tool calls.

Hidden checks and references are outside the searchable public project and are
used only for fixture validation and final scoring. All arms retain the same
target imports. No grading output is returned to Qwen; no repair is performed.
Candidate execution is resource bounded, not a security sandbox.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import importlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

import coding_benchmark as common


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FIXTURE = ROOT / 'tests/fixtures/repo_navigation/tasks.json'
ARMS = ('target_only', 'lexical', 'lexical_broad', 'relationship', 'serena')


def digest_text(text: str) -> str:
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def corpus_manifest(project: Path) -> dict:
    # No generated Serena configuration, caches, bytecode, tests, or answers.
    return {str(p.relative_to(project)): common.sha256(p)
            for p in sorted(project.rglob('*')) if p.is_file() and
            p.suffix in ('.py', '.md') and '.serena' not in p.relative_to(project).parts}


class TokenCounter:
    def __init__(self, binary: Path, model: Path):
        self.binary, self.model, self.cache = binary, model, {}
        self.elapsed_seconds = 0.0
        self.calls = 0

    def count(self, text: str) -> int:
        key = digest_text(text)
        if key not in self.cache:
            started = time.monotonic()
            result = subprocess.run([str(self.binary), '-m', str(self.model), '--stdin',
                                     '--ids', '--no-bos', '--no-escape', '--offline'], input=text,
                                    capture_output=True, text=True, timeout=15)
            if result.returncode:
                raise RuntimeError('llama-tokenize failed: ' + result.stderr[-1000:])
            tokens = ast.literal_eval(result.stdout.strip())
            if not isinstance(tokens, list) or any(not isinstance(t, int) for t in tokens):
                raise ValueError('unexpected tokenizer output')
            self.cache[key] = len(tokens)
            self.elapsed_seconds += time.monotonic() - started
            self.calls += 1
        return self.cache[key]


def source_index(project: Path) -> tuple[dict, dict]:
    symbols, modules = {}, {}
    for path in sorted(project.rglob('*.py')):
        relative = str(path.relative_to(project))
        if '.serena' in path.relative_to(project).parts:
            continue
        body = path.read_text(encoding='utf-8')
        tree = ast.parse(body, filename=relative)
        imports = {}
        for item in tree.body:
            if isinstance(item, ast.ImportFrom) and item.module and not item.level:
                imported_path = item.module.replace('.', '/') + '.py'
                for alias in item.names:
                    imports[alias.asname or alias.name] = (imported_path, alias.name)
        modules[relative] = {'source': body, 'lines': body.splitlines(), 'imports': imports}
        for item in tree.body:
            if not isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            start = min([item.lineno] + [d.lineno for d in item.decorator_list])
            symbols[(relative, item.name)] = {
                'path': relative, 'name': item.name, 'start': start, 'end': item.end_lineno,
                'body': '\n'.join(body.splitlines()[start - 1:item.end_lineno]),
                'calls': sorted({n.func.id for n in ast.walk(item)
                                 if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}),
            }
    return symbols, modules


def derive_seeds(task: dict, symbols: dict, modules: dict) -> list[tuple[str, str]]:
    target = modules[task['target_file']]
    # Public imports only; no oracle-required symbol list drives retrieval.
    return [value for value in target['imports'].values() if value in symbols]


def relationships(seeds: list, symbols: dict, modules: dict, depth: int = 2) -> list:
    queue = [(seed, 0) for seed in seeds]
    result, seen = [], set()
    for key, distance in queue:
        if key in seen or key not in symbols:
            continue
        seen.add(key)
        result.append(key)
        if distance == depth:
            continue
        current = symbols[key]
        for name in current['calls']:
            local = (current['path'], name)
            destination = local if local in symbols else modules[current['path']]['imports'].get(name)
            if destination in symbols:
                queue.append((destination, distance + 1))
    return result


def render_block(path: str, start: int, end: int, body: str) -> str:
    return f'# {path}:{start}-{end}\n{body.rstrip()}\n'


def pack_blocks(blocks: list[dict], counter: TokenCounter, budget: int) -> dict:
    packed, kept, skipped = '', [], []
    for block in blocks:
        proposal = packed + ('\n' if packed else '') + block['text']
        if counter.count(proposal) <= budget:
            packed = proposal
            kept.append({k:v for k,v in block.items() if k != 'text'})
        else:
            skipped.append({k:v for k,v in block.items() if k != 'text'})
    return {'context': packed, 'context_tokens': counter.count(packed),
            'context_chars': len(packed), 'kept': kept, 'skipped': skipped,
            'sha256': digest_text(packed)}


def lexical_blocks(project: Path, task: dict, seeds: list, modules: dict, scoped: bool = True) -> tuple[list, dict]:
    # A strong text-search baseline follows one level of imports from the known
    # seed files before searching. It receives the same public path information.
    expanded = list(seeds)
    for path, _ in seeds:
        expanded.extend(value for value in modules[path]['imports'].values()
                        if value[0] in modules)
    expanded = list(dict.fromkeys(expanded))
    names = sorted({name for _, name in expanded})
    command = ['rg', '--json', '-n', '-w', '--glob', '*.py']
    for name in names:
        command += ['-e', name]
    command.append('.')
    response = subprocess.run(command, cwd=project, capture_output=True, text=True, timeout=10)
    if response.returncode not in (0, 1):
        raise RuntimeError('ripgrep failed: ' + response.stderr)
    seed_paths = {path for path, _ in seeds}
    exact_paths = {path for path, _ in expanded}
    seed_names = {name for _, name in seeds}
    candidates = []
    for line in response.stdout.splitlines():
        event = json.loads(line)
        if event['type'] != 'match':
            continue
        data = event['data']
        path = data['path']['text'].removeprefix('./')
        if path == task['target_file']:
            continue
        if scoped and path not in exact_paths:
            continue
        text = data['lines']['text']
        number = data['line_number']
        matched = {m['match']['text'] for m in data['submatches']}
        definition = bool(re.match(r'^\s*(?:async\s+)?(?:def|class)\s+', text))
        score = ((100 if path in seed_paths else 50 if path in exact_paths else 0)
                 + (30 if definition else 0) + 5 * len(matched & seed_names) + len(matched))
        candidates.append((-score, path, number))
    covered, blocks = {}, []
    for negative_score, path, number in sorted(candidates):
        lines = modules[path]['lines']
        start, end = max(1, number - 4), min(len(lines), number + 14)
        # Overlapping lines are not repeated. Adjacent uncovered runs form a
        # snippet; complete lines are retained, with explicit source locations.
        unseen = [n for n in range(start, end + 1) if n not in covered.setdefault(path, set())]
        runs = []
        for n in unseen:
            if runs and n == runs[-1][-1] + 1:
                runs[-1].append(n)
            else:
                runs.append([n])
        for run in runs:
            body = '\n'.join(lines[run[0] - 1:run[-1]])
            blocks.append({'path': path, 'start': run[0], 'end': run[-1],
                           'rank_score': -negative_score,
                           'text': render_block(path, run[0], run[-1], body)})
            covered[path].update(run)
    return blocks, {'command': command, 'matches': len(candidates), 'raw': response.stdout,
                    'restricted_to_public_import_paths': scoped,
                    'expanded_public_identifiers': [{'path':p,'name':n} for p,n in expanded]}


def test_child(request_path: Path, result_path: Path) -> int:
    request = json.loads(request_path.read_text(encoding='utf-8'))
    limited = common.set_test_limits(request['cpu_seconds'])
    sys.path.insert(0, request['project'])
    results = []
    for check in request['tests']:
        try:
            module = importlib.import_module(request['module'])
            module = importlib.reload(module)
            exec(compile(request['code'], '<candidate>', 'exec'), module.__dict__)
            if not callable(module.__dict__.get(request['function'])):
                raise AssertionError('required function missing')
            exec(compile(check['code'], '<hidden-check>', 'exec'), module.__dict__)
            row = {'label': check['label'], 'passed': True}
        except BaseException as error:
            row = {'label': check['label'], 'passed': False,
                   'error': type(error).__name__ + ': ' + str(error)[:500]}
        results.append(row)
        common.write_json(result_path, {'tests': results, 'resource_limits_applied': limited})
    return 0


def grade(code: str, task: dict, project: Path, directory: Path) -> dict:
    directory.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='cognos-nav-check-') as temp:
        temporary = Path(temp)
        # Candidates get a disposable source copy, not the searchable corpus.
        private_project = temporary / 'project'
        shutil.copytree(project, private_project, ignore=shutil.ignore_patterns('.serena', '__pycache__'))
        request_path, result_path = temporary / 'request.json', temporary / 'result.json'
        common.write_json(request_path, {'project': str(private_project), 'module': task['module'],
                                         'function': task['function'], 'code': code,
                                         'tests': task['tests'], 'cpu_seconds': 3})
        # -I suppresses script-directory imports, so the child explicitly adds
        # this tool directory before importing the shared resource-limit helper.
        launcher = ('import runpy,sys; sys.path.insert(0,' + repr(str(Path(__file__).parent)) +
                    '); runpy.run_path(' + repr(str(Path(__file__).resolve())) + ',run_name="__main__")')
        process = common.run_process([sys.executable, '-I', '-S', '-c', launcher,
                                      '--_test-child', str(request_path), str(result_path)],
                                     temporary, common.minimal_test_env(), 5,
                                     directory / 'stdout.txt', directory / 'stderr.txt')
        saved = json.loads(result_path.read_text()) if result_path.exists() else {'tests':[]}
        completed = {r['label']:r for r in saved['tests']}
        checks = [completed.get(c['label'], {'label':c['label'],'passed':False,
                    'error':'check process timeout/early exit'}) for c in task['tests']]
        return {'tests': checks, 'passed_groups': sum(c['passed'] for c in checks),
                'total_groups': len(checks), 'all_passed': all(c['passed'] for c in checks)
                 and process['returncode'] == 0 and not process['timed_out'],
                'process': process, 'resource_limits_applied': saved.get('resource_limits_applied',False)}


def prepare(args) -> None:
    if args.output.exists():
        raise ValueError('preparation output must be new')
    args.output.mkdir(parents=True)
    fixture = json.loads(args.fixture.read_text())
    project = args.project.resolve()
    manifest = corpus_manifest(project)
    symbols, modules = source_index(project)
    counter = TokenCounter(args.tokenizer, args.model)
    prepared = {'schema_version':1,'fixture_sha256':common.sha256(args.fixture),
                'source_manifest':manifest, 'source_manifest_sha256':digest_text(json.dumps(manifest,sort_keys=True)),
                'context_token_budget':args.context_budget,'output_token_ceiling':512,
                'protocol':'same public import seeds; no hidden feedback; static controller, not autonomous tool use',
                'arms':list(ARMS),'tasks':[], 'serena_probe':None}
    all_keys, task_keys = [], {}
    for task in fixture['tasks']:
        seeds = derive_seeds(task, symbols, modules)
        # Metadata is audited against automatic public import discovery only.
        declared = [(s['path'], s['name']) for s in task['seed_symbols']]
        if seeds != declared:
            raise ValueError('seed metadata differs from target imports: ' + task['id'])
        task_keys[task['id']] = relationships(seeds, symbols, modules)
        all_keys.extend(task_keys[task['id']])
        reference = grade(task['reference_solution'], task, project,
                          args.output / 'fixture_validation' / task['id'] / 'reference')
        broken = grade('def ' + task['function'] + '(*args, **kwargs):\n    return []\n', task, project,
                       args.output / 'fixture_validation' / task['id'] / 'empty_mutant')
        if not reference['all_passed'] or broken['all_passed']:
            raise ValueError('fixture validation failed: ' + task['id'])
        common.write_json(args.output / 'fixture_validation' / task['id'] / 'results.json',
                          {'reference':reference,'empty_mutant':broken})
    all_keys = list(dict.fromkeys(all_keys))
    requests = [{'tool':'find_symbol','arguments':{'name_path_pattern':name,'relative_path':path,
                 'include_body':True,'max_answer_chars':16000}} for path,name in all_keys]
    request_path, result_path = args.output/'serena_requests.json', args.output/'serena_results.json'
    common.write_json(request_path, requests)
    settings = project / '.serena/project.yml'
    settings.parent.mkdir(exist_ok=True)
    settings.write_text('project_name: cognos-repo-navigation\nlanguages: [python]\nread_only: true\nignored_paths: []\n')
    env = os.environ.copy()
    env['PATH'] = str(args.serena_python.parent) + os.pathsep + env.get('PATH',os.defpath)
    process = common.run_process([str(args.serena_python), str(ROOT/'tools/serena_context_probe.py'),
        '--project',str(project),'--requests',str(request_path),'--output',str(result_path),
        '--state-dir',str(args.output/'serena_state')], project, env, 150,
        args.output/'serena.stdout.txt',args.output/'serena.stderr.txt')
    if process['returncode'] != 0 or not result_path.exists():
        raise RuntimeError('actual Serena probe did not complete; no AST fallback is allowed')
    probe = json.loads(result_path.read_text())
    prepared['serena_probe'] = {k:v for k,v in probe.items() if k != 'calls'}
    prepared['serena_probe']['process'] = process
    serena_symbols = {}
    for key, call in zip(all_keys, probe['calls'], strict=True):
        matches = [s for s in (call.get('parsed') or [])
                   if s.get('relative_path') == key[0] and s.get('name_path') == key[1] and s.get('body')]
        if not call['ok'] or len(matches) != 1:
            raise RuntimeError('missing/ambiguous actual Serena definition: ' + repr(key))
        serena_symbols[key] = matches[0]
    for task in fixture['tasks']:
        directory = args.output / 'contexts' / task['id']
        directory.mkdir(parents=True)
        seeds = derive_seeds(task,symbols,modules)
        started = time.monotonic()
        lexical, lexical_audit = lexical_blocks(project,task,seeds,modules,scoped=True)
        lexical_seconds = time.monotonic()-started
        (directory/'lexical.rg.jsonl').write_text(lexical_audit.pop('raw'),encoding='utf-8')
        common.write_json(directory/'lexical_policy.json',lexical_audit)
        started = time.monotonic()
        broad, broad_audit = lexical_blocks(project,task,seeds,modules,scoped=False)
        broad_seconds = time.monotonic()-started
        (directory/'lexical_broad.rg.jsonl').write_text(broad_audit.pop('raw'),encoding='utf-8')
        common.write_json(directory/'lexical_broad_policy.json',broad_audit)
        started = time.monotonic()
        graph = []
        for key in task_keys[task['id']]:
            item = symbols[key]
            graph.append({'path':item['path'],'name':item['name'],'start':item['start'],'end':item['end'],
                          'text':render_block(item['path'],item['start'],item['end'],item['body'])})
        relationship_seconds = time.monotonic()-started
        actual = []
        for key in task_keys[task['id']]:
            item = serena_symbols[key]
            start,end = item['body_location']['start_line']+1,item['body_location']['end_line']+1
            actual.append({'path':item['relative_path'],'name':item['name_path'],'start':start,'end':end,
                           'text':render_block(item['relative_path'],start,end,item['body'])})
        public = {key:task[key] for key in ('id','function','module','target_file','specification')}
        public['seeds'] = [{'path':p,'name':n} for p,n in seeds]
        public['contexts'] = {}
        public['retrieval_seconds'] = {'lexical':lexical_seconds,'lexical_broad':broad_seconds,
                                      'relationship_excluding_shared_index':relationship_seconds,
                                      'serena':None}
        for arm,blocks in [('target_only',[]),('lexical',lexical),('lexical_broad',broad),('relationship',graph),('serena',actual)]:
            pack = pack_blocks(blocks,counter,args.context_budget)
            context_path = directory/(arm+'.txt')
            context_path.write_text(pack.pop('context'),encoding='utf-8')
            prompt = (task['specification']+'\n\nTarget module: '+task['target_file']+'\n```python\n'+
                      modules[task['target_file']]['source']+'```\n\nRepository source excerpts:\n'+
                      context_path.read_text()+'\n'+fixture['generation_instruction']+'\n')
            prompt_path = directory/(arm+'.prompt.txt')
            prompt_path.write_text(prompt,encoding='utf-8')
            prompt_tokens = counter.count(prompt)
            if prompt_tokens > 3200:
                raise ValueError('user prompt leaves insufficient 4096 context margin')
            pack.update(user_prompt_tokens=prompt_tokens,prompt_sha256=digest_text(prompt),
                        context_file=str(context_path.relative_to(args.output)),
                        prompt_file=str(prompt_path.relative_to(args.output)))
            public['contexts'][arm] = pack
        prepared['tasks'].append(public)
        print('prepared',task['id'],{a:public['contexts'][a]['context_tokens'] for a in ARMS},flush=True)
    if manifest != corpus_manifest(project):
        raise RuntimeError('public source changed during preparation')
    prepared['tokenizer'] = {'binary':str(args.tokenizer),'binary_sha256':common.sha256(args.tokenizer),
                             'model':str(args.model),'calls':counter.calls,'elapsed_seconds':counter.elapsed_seconds,
                             'note':'exact GGUF user-text token counts; runtime system/chat wrapper excluded'}
    common.write_json(args.output/'prepared.json',prepared)
    shutil.copyfile(args.fixture,args.output/'frozen_tasks.json')
    common.write_json(args.output/'source_manifest.json',manifest)
    print('FROZEN',args.output/'prepared.json',flush=True)


def run(args) -> None:
    prepared = json.loads((args.prepared/'prepared.json').read_text())
    fixture_path = args.prepared/'frozen_tasks.json'
    fixture = json.loads(fixture_path.read_text())
    if common.sha256(fixture_path) != prepared['fixture_sha256']:
        raise RuntimeError('frozen fixture hash changed')
    if corpus_manifest(args.project) != prepared['source_manifest']:
        raise RuntimeError('public source differs from frozen manifest')
    output = args.prepared/'inference'
    if output.exists():
        raise ValueError('inference output must be new; do not overwrite recorded trials')
    output.mkdir()
    before_binary = common.sha256(args.binary)
    frozen_files = {'runner.py':Path(__file__), 'grading_helper.py':Path(common.__file__),
                    'serena_probe.py':ROOT/'tools/serena_context_probe.py',
                    'llama_cli_wrapper':args.llama_cli,
                    'runtime_source.cpp':ROOT/'src/runtime/local_model_runtime.cpp'}
    snapshots = output/'frozen_implementation'
    snapshots.mkdir()
    implementation = {}
    for name,path in frozen_files.items():
        shutil.copyfile(path,snapshots/name)
        implementation[name] = {'source':str(path),'sha256':common.sha256(path)}
    common.write_json(output/'implementation_manifest.json',implementation)
    rows = []
    started = time.monotonic()
    for index,(task,public) in enumerate(zip(fixture['tasks'],prepared['tasks'],strict=True)):
        order = ARMS[index % len(ARMS):] + ARMS[:index % len(ARMS)]
        for arm in order:
            directory = output/task['id']/arm
            directory.mkdir(parents=True)
            context = public['contexts'][arm]
            prompt_path = args.prepared/context['prompt_file']
            if common.sha256(prompt_path) != context['prompt_sha256']:
                raise RuntimeError('prepared prompt changed')
            env = os.environ.copy()
            env.pop('COGNOS_EVAL_MODE',None)
            env.pop('COGNOS_ACTIVE_ADAPTER',None)
            env.update(COGNOS_REPO_ROOT=str(ROOT),COGNOS_STORAGE_ROOT=str(directory/'storage'),
                       COGNOS_LOCAL_MODEL=str(args.model),COGNOS_LLAMA_CLI=str(args.llama_cli))
            runtime_path = directory/'runtime.json'
            process = common.run_process([str(args.binary),'--arm','direct','--prompt-file',str(prompt_path),
                '--output',str(runtime_path),'--max-tokens','512'],ROOT,env,90,
                directory/'generation.stdout.txt',directory/'generation.stderr.txt')
            row = {'task_id':task['id'],'arm':arm,'functional_pass':False,'passed_groups':0,
                   'total_groups':len(task['tests']),'context_tokens':context['context_tokens'],
                   'user_prompt_tokens':context['user_prompt_tokens'],'process':process,
                   'calls':0,'actual_generation_tokens':None,'status':'runtime_error'}
            events = common.collect_journal(Path(str(runtime_path)+'.calls.jsonl'))
            row['calls'] = sum(event.get('event')=='start' for event in events)
            if process['returncode'] == 0 and runtime_path.exists():
                result = json.loads(runtime_path.read_text())
                row['calls'] = result['runtime_call_count']
                row['runtime_elapsed_seconds'] = result['elapsed_seconds']
                row['generation_ok'] = result['generation_ok']
                answer = result['answer']
                (directory/'answer.txt').write_text(answer,encoding='utf-8')
                try:
                    code,envelope = common.extract_code(answer,task['function'])
                    (directory/'candidate.py').write_text(code,encoding='utf-8')
                    report = grade(code,task,args.project,directory/'grade')
                    row.update(status='scored',envelope=envelope,candidate_sha256=digest_text(code),
                               functional_pass=report['all_passed'] and result['generation_ok'],passed_groups=report['passed_groups'],
                               grading=report)
                except (ValueError,SyntaxError) as error:
                    row.update(status='invalid_code',error=str(error))
            common.write_json(directory/'result.json',row)
            rows.append(row)
            print(task['id'],arm,row['functional_pass'],f"{row['passed_groups']}/{row['total_groups']}",
                  f"{process['elapsed_seconds']:.2f}s",flush=True)
            common.write_json(output/'results.json',rows)
    summary = {'schema_version':1,'task_count':len(fixture['tasks']),
               'physical_model_calls':sum(r['calls'] for r in rows),'conditions':{},
               'total_wall_seconds':time.monotonic()-started,'fixture_sha256':prepared['fixture_sha256'],
               'binary_sha256_before':before_binary,'binary_sha256_after':common.sha256(args.binary),
               'implementation_unchanged':all(common.sha256(Path(item['source']))==item['sha256'] for item in implementation.values()),
               'model_sha256':common.sha256(args.model),
               'notes':['Custom small repository; descriptive evidence only.','No hidden check used in retrieval or generation.',
                        'Host chooses all retrieval; not autonomous Qwen tool selection.',
                        'Graphify-inspired local AST arm, not actual Graphify service.',
                        'Same source-selection policy for AST and actual Serena definition bodies.',
                        '512 output token ceiling each; actual generation token usage unavailable.',
                        'Order rotates; process startup included; OS/model caches not explicitly reset.']}
    for arm in ARMS:
        cases = [r for r in rows if r['arm']==arm]
        summary['conditions'][arm] = {'passed_tasks':sum(r['functional_pass'] for r in cases),
            'passed_groups':sum(r['passed_groups'] for r in cases),'total_groups':sum(r['total_groups'] for r in cases),
            'calls':sum(r['calls'] for r in cases),'wall_seconds':sum(r['process']['elapsed_seconds'] for r in cases),
            'mean_context_tokens':sum(r['context_tokens'] for r in cases)/len(cases),
            'mean_user_prompt_tokens':sum(r['user_prompt_tokens'] for r in cases)/len(cases),
            'format_failures':sum(r['status']=='invalid_code' for r in cases)}
    common.write_json(output/'summary.json',summary)
    print(json.dumps(summary,indent=2),flush=True)


def main() -> None:
    if len(sys.argv)>1 and sys.argv[1]=='--_test-child':
        raise SystemExit(test_child(Path(sys.argv[2]),Path(sys.argv[3])))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage',choices=['prepare','run'])
    parser.add_argument('--fixture',type=Path,default=DEFAULT_FIXTURE)
    parser.add_argument('--project',type=Path,default=DEFAULT_FIXTURE.parent/'project')
    parser.add_argument('--output',type=Path)
    parser.add_argument('--prepared',type=Path)
    parser.add_argument('--model',type=Path,required=True)
    parser.add_argument('--tokenizer',type=Path)
    parser.add_argument('--serena-python',type=Path)
    parser.add_argument('--context-budget',type=int,default=1500)
    parser.add_argument('--binary',type=Path)
    parser.add_argument('--llama-cli',type=Path)
    args = parser.parse_args()
    if args.stage=='prepare':
        if not all((args.output,args.tokenizer,args.serena_python)):
            parser.error('prepare needs --output --tokenizer --serena-python')
        prepare(args)
    else:
        if not all((args.prepared,args.binary,args.llama_cli)):
            parser.error('run needs --prepared --binary --llama-cli')
        run(args)


if __name__=='__main__':
    main()
