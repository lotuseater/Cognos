#!/usr/bin/env python3
"""Prepare and run the expanded repository retrieval study without hidden feedback.

The three conditions are target_only, lexical, and serena. Lexical retrieval
reads complete public import files when the common token budget permits, then
falls back to scoped exact-word search windows. Serena supplies actual recorded
definition bodies selected from the same public import seeds and a fixed depth-2
call traversal. AST bodies are retained only as an independent fidelity receipt,
never as replacement Serena output or a duplicate inference condition.

Prepare once with the pinned 1.5B tokenizer; reuse those exact prompt files for
both models. A different model requires --tokenizer at run time to verify the
same contexts/prompts still fit the declared ceilings. Public development checks
are shown identically in every condition. References, mutants, and hidden checks
are outside the public project and never enter generation prompts.

Examples:
  python tools/expanded_navigation_benchmark.py validate --output /tmp/new-validation
  python tools/expanded_navigation_benchmark.py prepare --output /tmp/new-prepared \
    --model MODEL --tokenizer LLAMA_TOKENIZE --serena-python SERENA_VENV_PYTHON
  python tools/expanded_navigation_benchmark.py run --prepared /tmp/new-prepared \
    --output /tmp/new-model-results --model MODEL --tokenizer LLAMA_TOKENIZE \
    --binary COGNOS_BENCHMARK --llama-cli PINNED_WRAPPER --model-label qwen-1.5b

Candidate execution is resource-bounded subprocess isolation, not a security
sandbox. No model calls occur during validate or prepare.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import sys
import time

import coding_benchmark as common
import repo_navigation_benchmark as nav


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FIXTURE = ROOT / 'tests/fixtures/repo_navigation_expanded/tasks.json'
ARMS = ('target_only', 'lexical', 'serena')


def load_fixture(path: Path) -> dict:
    fixture = json.loads(path.read_text(encoding='utf-8'))
    if len(fixture['tasks']) != 16 or fixture['output_token_ceiling'] != 512:
        raise ValueError('expanded protocol requires sixteen tasks and ceiling 512')
    ids = set()
    for task in fixture['tasks']:
        if task['id'] in ids or not task.get('family'):
            raise ValueError('task identity/family is invalid')
        ids.add(task['id'])
        for group, count in (('public_tests', 3), ('hidden_tests', 7)):
            if len(task[group]) != count or len({c['label'] for c in task[group]}) != count:
                raise ValueError('invalid check count/labels: ' + task['id'])
        common.extract_code(task['reference_solution'], task['function'])
    return fixture


def new_output(path: Path) -> Path:
    path = path.resolve()
    if path.is_relative_to(ROOT):
        raise ValueError('result/storage directories must be outside the repository')
    if path.exists():
        raise ValueError('output must be new; recorded evidence is never overwritten')
    path.mkdir(parents=True)
    return path


def all_checks(task: dict) -> list:
    return [dict(check, label=group + '/' + check['label'])
            for group in ('public_tests', 'hidden_tests') for check in task[group]]


def validate_fixture(fixture: dict, project: Path, output: Path,
                     counter: nav.TokenCounter | None = None) -> dict:
    rows = []
    for task in fixture['tasks']:
        graded_task = dict(task, tests=all_checks(task))
        directory = output / task['id']
        reference = nav.grade(task['reference_solution'], graded_task, project, directory / 'reference')
        if not reference['all_passed']:
            raise ValueError('reference failed: ' + task['id'])
        mutants = []
        for mutant in task['mutants']:
            compile(mutant['source'], '<semantic-mutant>', 'exec')
            result = nav.grade(mutant['source'], graded_task, project, directory / mutant['label'])
            if result['all_passed']:
                raise ValueError('semantic mutant survived: ' + task['id'] + '/' + mutant['label'])
            mutants.append({'label': mutant['label'], 'grading': result})
        tokens = None if counter is None else counter.count('```python\n' + task['reference_solution'] + '```\n')
        if tokens is not None and tokens > fixture['output_token_ceiling']:
            raise ValueError('reference cannot fit output ceiling: ' + task['id'])
        row = {'task_id': task['id'], 'family': task['family'], 'reference': reference,
               'reference_tokens_including_fence': tokens, 'mutants': mutants}
        common.write_json(directory / 'validation.json', row)
        rows.append(row)
    report = {'tasks': len(rows), 'public_groups': 48, 'hidden_groups': 112,
              'reference_passed_groups': sum(r['reference']['passed_groups'] for r in rows),
              'semantic_mutants_rejected': sum(len(r['mutants']) for r in rows),
              'model_inference_calls': 0, 'rows': rows}
    common.write_json(output / 'summary.json', report)
    return report


def scoped_lexical(project: Path, task: dict, seeds: list, modules: dict) -> tuple[list, dict]:
    windows, audit = nav.lexical_blocks(project, task, seeds, modules, scoped=True)
    paths = list(dict.fromkeys(path for path, _ in seeds))
    for path in list(paths):
        paths.extend(destination for destination, _ in modules[path]['imports'].values()
                     if destination in modules and destination not in paths)
    whole = []
    for path in paths:
        end = len(modules[path]['lines'])
        whole.append({'path': path, 'start': 1, 'end': end, 'selection': 'complete_public_import_file',
                      'text': nav.render_block(path, 1, end, modules[path]['source'])})
    audit['policy'] = 'Complete directly imported source files, then one import level; scoped rg windows only for files that do not fit.'
    return whole + [dict(block, selection='scoped_rg_window') for block in windows], audit


def pack_lexical(blocks: list, counter: nav.TokenCounter, budget: int) -> dict:
    # Do not duplicate windows after accepting that file in full.
    packed, kept, skipped, complete_paths = '', [], [], set()
    for block in blocks:
        if block['selection'] == 'scoped_rg_window' and block['path'] in complete_paths:
            continue
        proposal = packed + ('\n' if packed else '') + block['text']
        record = {key: value for key, value in block.items() if key != 'text'}
        if counter.count(proposal) <= budget:
            packed = proposal
            kept.append(record)
            if block['selection'] == 'complete_public_import_file':
                complete_paths.add(block['path'])
        else:
            skipped.append(record)
    return {'context': packed, 'context_tokens': counter.count(packed), 'context_chars': len(packed),
            'kept': kept, 'skipped': skipped, 'sha256': nav.digest_text(packed)}


def make_prompt(task: dict, target: str, context: str, instruction: str) -> str:
    examples = '\n\n'.join('# ' + check['label'] + '\n' + check['code']
                            for check in task['public_tests'])
    return (task['specification'] + '\n\nTarget module: ' + task['target_file'] +
            '\n```python\n' + target + '```\n\nPublic development checks:\n```python\n' +
            examples + '```\n\nRepository source excerpts:\n' + context + '\n' + instruction + '\n')


def prepare(args) -> None:
    output = new_output(args.output)
    started = time.monotonic()
    fixture = load_fixture(args.fixture)
    project = args.project.resolve()
    manifest = nav.corpus_manifest(project)
    symbols, modules = nav.source_index(project)
    counter = nav.TokenCounter(args.tokenizer, args.model)
    validation = validate_fixture(fixture, project, output / 'fixture_validation', counter)
    task_keys, task_seeds, all_keys = {}, {}, []
    for task in fixture['tasks']:
        seeds = nav.derive_seeds(task, symbols, modules)
        if not seeds:
            raise ValueError('no public import seeds: ' + task['id'])
        task_seeds[task['id']] = seeds
        task_keys[task['id']] = nav.relationships(seeds, symbols, modules, depth=2)
        all_keys.extend(task_keys[task['id']])
    all_keys = list(dict.fromkeys(all_keys))
    if len(all_keys) > 128:
        raise ValueError('Serena probe limit exceeded; prepare a declared batch policy first')
    requests = [{'tool': 'find_symbol', 'arguments': {'name_path_pattern': name,
                 'relative_path': path, 'include_body': True, 'max_answer_chars': 20000}}
                for path, name in all_keys]
    request_path, result_path = output / 'serena_requests.json', output / 'serena_results.json'
    common.write_json(request_path, requests)
    settings = project / '.serena/project.yml'
    settings.parent.mkdir(exist_ok=True)
    settings.write_text('project_name: cognos-expanded-navigation\nlanguages: [python]\nread_only: true\nignored_paths: []\n', encoding='utf-8')
    env = os.environ.copy()
    env['PATH'] = str(args.serena_python.parent) + os.pathsep + env.get('PATH', os.defpath)
    process = common.run_process([str(args.serena_python), str(ROOT / 'tools/serena_context_probe.py'),
        '--project', str(project), '--requests', str(request_path), '--output', str(result_path),
        '--state-dir', str(output / 'serena_state'), '--total-timeout', '240'], project, env, 260,
        output / 'serena.stdout.txt', output / 'serena.stderr.txt')
    if process['returncode'] != 0 or process['timed_out'] or not result_path.exists():
        raise RuntimeError('actual Serena failed; no AST fallback is permitted')
    probe = json.loads(result_path.read_text(encoding='utf-8'))
    actual, fidelity = {}, []
    for key, call in zip(all_keys, probe['calls'], strict=True):
        matches = [item for item in (call.get('parsed') or []) if item.get('relative_path') == key[0]
                   and item.get('name_path') == key[1] and item.get('body')]
        if not call['ok'] or len(matches) != 1:
            raise RuntimeError('missing/ambiguous recorded Serena definition: ' + repr(key))
        actual[key] = matches[0]
        equal = matches[0]['body'].strip() == symbols[key]['body'].strip()
        fidelity.append({'path': key[0], 'name': key[1], 'source_text_equal': equal,
                         'serena_sha256': nav.digest_text(matches[0]['body']),
                         'ast_sha256': nav.digest_text(symbols[key]['body'])})
        if not equal:
            raise RuntimeError('Serena/source body disagreement requires review before inference: ' + repr(key))
    common.write_json(output / 'serena_source_fidelity.json', fidelity)
    prepared = {'schema_version': 1, 'suite_id': fixture['suite_id'], 'fixture_sha256': common.sha256(args.fixture),
                'arms': list(ARMS), 'context_token_budget': args.context_budget,
                'output_token_ceiling': fixture['output_token_ceiling'], 'source_manifest': manifest,
                'source_manifest_sha256': nav.digest_text(json.dumps(manifest, sort_keys=True)),
                'selection_policy': 'public target imports plus fixed depth-2 direct call traversal; host selects tools',
                'lexical_policy': 'complete public import files within budget; scoped exact-word rg windows as fallback',
                'validation_summary': {key: value for key, value in validation.items() if key != 'rows'},
                'serena_probe': {key: value for key, value in probe.items() if key != 'calls'},
                'serena_process': process, 'tasks': [], 'model_inference_calls': 0}
    for task in fixture['tasks']:
        directory = output / 'contexts' / task['id']
        directory.mkdir(parents=True)
        seeds = task_seeds[task['id']]
        retrieval_started = time.monotonic()
        lexical, audit = scoped_lexical(project, task, seeds, modules)
        lexical_seconds = time.monotonic() - retrieval_started
        (directory / 'lexical.rg.jsonl').write_text(audit.pop('raw'), encoding='utf-8')
        common.write_json(directory / 'lexical_policy.json', audit)
        serena, graph = [], []
        for key in task_keys[task['id']]:
            item = actual[key]
            start, end = item['body_location']['start_line'] + 1, item['body_location']['end_line'] + 1
            serena.append({'path': item['relative_path'], 'name': item['name_path'], 'start': start, 'end': end,
                           'text': nav.render_block(item['relative_path'], start, end, item['body'])})
            source = symbols[key]
            graph.append(nav.render_block(source['path'], source['start'], source['end'], source['body']))
        (directory / 'ast_fidelity_only.txt').write_text('\n'.join(graph), encoding='utf-8')
        public = {key: task[key] for key in ('id', 'family', 'function', 'module', 'target_file', 'specification', 'public_tests')}
        public.update(seeds=[{'path': path, 'name': name} for path, name in seeds], contexts={},
                      retrieval_seconds={'lexical': lexical_seconds, 'serena_batch_shared': None})
        for arm, blocks in (('target_only', []), ('lexical', lexical), ('serena', serena)):
            pack = (pack_lexical(blocks, counter, args.context_budget) if arm == 'lexical'
                    else nav.pack_blocks(blocks, counter, args.context_budget))
            context = pack.pop('context')
            context_path = directory / (arm + '.txt')
            context_path.write_text(context, encoding='utf-8')
            prompt = make_prompt(task, modules[task['target_file']]['source'], context, fixture['generation_instruction'])
            prompt_path = directory / (arm + '.prompt.txt')
            prompt_path.write_text(prompt, encoding='utf-8')
            prompt_tokens = counter.count(prompt)
            if prompt_tokens > 3200:
                raise ValueError('user prompt exceeds the declared 4096-context margin: ' + task['id'])
            pack.update(user_prompt_tokens=prompt_tokens, prompt_sha256=nav.digest_text(prompt),
                        context_file=str(context_path.relative_to(output)), prompt_file=str(prompt_path.relative_to(output)))
            public['contexts'][arm] = pack
        prepared['tasks'].append(public)
        print('prepared', task['id'], {arm: public['contexts'][arm]['context_tokens'] for arm in ARMS}, flush=True)
    if nav.corpus_manifest(project) != manifest:
        raise RuntimeError('public source changed during preparation')
    prepared['tokenizer'] = {'binary': str(args.tokenizer), 'binary_sha256': common.sha256(args.tokenizer),
                             'model': str(args.model), 'model_sha256': common.sha256(args.model),
                             'calls': counter.calls, 'elapsed_seconds': counter.elapsed_seconds,
                             'note': 'literal user-text tokens; runtime system/chat template excluded'}
    prepared['preparation_wall_seconds'] = time.monotonic() - started
    shutil.copyfile(args.fixture, output / 'frozen_tasks.json')
    shutil.copytree(project, output / 'public_project', ignore=shutil.ignore_patterns('.serena', '__pycache__'))
    common.write_json(output / 'source_manifest.json', manifest)
    common.write_json(output / 'public_tasks.json', [{key: value for key, value in task.items() if key != 'contexts'}
                                                   for task in prepared['tasks']])
    common.write_json(output / 'prepared.json', prepared)
    print('FROZEN', output / 'prepared.json', flush=True)


def verify_prepared(args, prepared: dict) -> list:
    if common.sha256(args.prepared / 'frozen_tasks.json') != prepared['fixture_sha256']:
        raise RuntimeError('frozen fixture hash changed')
    if nav.corpus_manifest(args.project) != prepared['source_manifest']:
        raise RuntimeError('public source changed since preparation')
    model_hash = common.sha256(args.model)
    if model_hash != prepared['tokenizer']['model_sha256'] and args.tokenizer is None:
        raise ValueError('a different model requires --tokenizer to verify the fixed prompt budget')
    counter = nav.TokenCounter(args.tokenizer, args.model) if args.tokenizer else None
    audit = []
    for task in prepared['tasks']:
        for arm in args.arms:
            context = task['contexts'][arm]
            prompt_path, context_path = args.prepared / context['prompt_file'], args.prepared / context['context_file']
            if common.sha256(prompt_path) != context['prompt_sha256'] or common.sha256(context_path) != context['sha256']:
                raise RuntimeError('prepared prompt/context changed')
            prompt_count = context['user_prompt_tokens'] if counter is None else counter.count(prompt_path.read_text(encoding='utf-8'))
            context_count = context['context_tokens'] if counter is None else counter.count(context_path.read_text(encoding='utf-8'))
            if prompt_count > 3200 or context_count > prepared['context_token_budget']:
                raise ValueError('fixed context does not fit this model; do not silently repack')
            audit.append({'task_id': task['id'], 'arm': arm, 'prompt_sha256': context['prompt_sha256'],
                          'context_sha256': context['sha256'], 'user_prompt_tokens': prompt_count,
                          'context_tokens': context_count,
                          'counts_match_preparation': prompt_count == context['user_prompt_tokens'] and context_count == context['context_tokens']})
    return audit


def run(args) -> None:
    prepared = json.loads((args.prepared / 'prepared.json').read_text(encoding='utf-8'))
    fixture = load_fixture(args.prepared / 'frozen_tasks.json')
    if any(arm not in prepared['arms'] for arm in args.arms):
        raise ValueError('requested arm was not prepared')
    token_audit = verify_prepared(args, prepared)
    output = new_output(args.output)
    common.write_json(output / 'token_budget_verification.json', token_audit)
    frozen = {'runner.py': Path(__file__), 'retrieval_grading_helpers.py': Path(nav.__file__),
              'common_helpers.py': Path(common.__file__), 'serena_probe.py': ROOT / 'tools/serena_context_probe.py',
              'runtime_source.cpp': ROOT / 'src/runtime/local_model_runtime.cpp', 'llama_cli_wrapper': args.llama_cli}
    snapshots = output / 'frozen_implementation'
    snapshots.mkdir()
    implementation = {}
    for name, path in frozen.items():
        shutil.copyfile(path, snapshots / name)
        implementation[name] = {'source': str(path), 'sha256': common.sha256(path)}
    common.write_json(output / 'implementation_manifest.json', implementation)
    binary_before = common.sha256(args.binary)
    task_lookup = {task['id']: task for task in fixture['tasks']}
    tokens = {(row['task_id'], row['arm']): row for row in token_audit}
    rows, started = [], time.monotonic()
    for index, public in enumerate(prepared['tasks']):
        task = task_lookup[public['id']]
        order = args.arms[index % len(args.arms):] + args.arms[:index % len(args.arms)]
        for arm in order:
            directory = output / task['id'] / arm
            directory.mkdir(parents=True)
            prompt_path = args.prepared / public['contexts'][arm]['prompt_file']
            runtime_path = directory / 'runtime.json'
            env = os.environ.copy()
            env.pop('COGNOS_EVAL_MODE', None)
            env.pop('COGNOS_ACTIVE_ADAPTER', None)
            env.update(COGNOS_REPO_ROOT=str(ROOT), COGNOS_STORAGE_ROOT=str(directory / 'storage'),
                       COGNOS_LOCAL_MODEL=str(args.model), COGNOS_LLAMA_CLI=str(args.llama_cli))
            process = common.run_process([str(args.binary), '--arm', 'direct', '--prompt-file', str(prompt_path),
                '--output', str(runtime_path), '--max-tokens', str(prepared['output_token_ceiling'])], ROOT, env,
                args.generation_timeout, directory / 'generation.stdout.txt', directory / 'generation.stderr.txt')
            row = {'task_id': task['id'], 'family': task['family'], 'arm': arm, 'process': process,
                   'generation_ok': False, 'status': 'runtime_error', 'functional_pass': False,
                   'public_passed': 0, 'public_total': 3, 'hidden_passed': 0, 'hidden_total': 7,
                   'actual_generation_tokens': None, 'tokens': tokens[(task['id'], arm)]}
            events = common.collect_journal(Path(str(runtime_path) + '.calls.jsonl'))
            row['calls'] = sum(event.get('event') == 'start' for event in events)
            if process['returncode'] == 0 and not process['timed_out'] and runtime_path.exists():
                result = json.loads(runtime_path.read_text(encoding='utf-8'))
                row.update(generation_ok=result['generation_ok'], calls=result['runtime_call_count'],
                           runtime_elapsed_seconds=result['elapsed_seconds'])
                (directory / 'answer.txt').write_text(result['answer'], encoding='utf-8')
                try:
                    code, envelope = common.extract_code(result['answer'], task['function'])
                    (directory / 'candidate.py').write_text(code, encoding='utf-8')
                    row.update(status='candidate_frozen', candidate_sha256=nav.digest_text(code), envelope=envelope)
                except (ValueError, SyntaxError) as error:
                    row.update(status='invalid_code', error=str(error))
            rows.append(row)
            common.write_json(directory / 'generation_result.json', row)
            common.write_json(output / 'generation_results.json', rows)
            print('generated', task['id'], arm, row['status'], flush=True)
    common.write_json(output / 'selections_before_grading.json', {'model_calls_complete': True, 'rows': rows})
    # No public or hidden candidate result can change any generation or selection.
    for row in rows:
        task, directory = task_lookup[row['task_id']], output / row['task_id'] / row['arm']
        if row['status'] == 'candidate_frozen':
            candidate = (directory / 'candidate.py').read_text(encoding='utf-8')
            if nav.digest_text(candidate) != row['candidate_sha256']:
                raise RuntimeError('candidate changed before grading')
            for group, prefix in (('public_tests', 'public'), ('hidden_tests', 'hidden')):
                grading = nav.grade(candidate, dict(task, tests=task[group]), args.project, directory / prefix)
                row[prefix + '_grading'] = grading
                row[prefix + '_passed'] = grading['passed_groups']
            row['functional_pass'] = (row['generation_ok'] and row['public_grading']['all_passed']
                                      and row['hidden_grading']['all_passed'])
            row['status'] = 'scored'
        common.write_json(directory / 'result.json', row)
        print('scored', row['task_id'], row['arm'], row['functional_pass'],
              f"public={row['public_passed']}/3 hidden={row['hidden_passed']}/7", flush=True)
    common.write_json(output / 'results.json', rows)
    summary = {'schema_version': 1, 'model_label': args.model_label, 'task_count': len(fixture['tasks']),
               'arms': args.arms, 'fixture_sha256': prepared['fixture_sha256'],
               'prepared_sha256': common.sha256(args.prepared / 'prepared.json'),
               'model_sha256': common.sha256(args.model), 'binary_sha256_before': binary_before,
               'binary_sha256_after': common.sha256(args.binary),
               'implementation_unchanged': all(common.sha256(Path(item['source'])) == item['sha256'] for item in implementation.values()),
               'physical_model_calls': sum(row['calls'] for row in rows),
               'wall_seconds_including_grading': time.monotonic() - started, 'conditions': {},
               'notes': ['Fresh custom integration tasks; descriptive pilot, not a public benchmark.',
                         'Host performs fixed retrieval; this is not autonomous model tool selection.',
                         'Actual Serena definitions are recorded; AST is fidelity-only, not Graphify service.',
                         'Same frozen prompt bytes reused across models; no hidden or public grading feedback.',
                         '512 output ceiling, temperature0; CLI wrapper controls seed/thread configuration.',
                         'Actual generated-token counts and finish reasons are unavailable.',
                         'Generation time includes CLI/model startup; OS caches are not explicitly reset.']}
    for arm in args.arms:
        cases = [row for row in rows if row['arm'] == arm]
        summary['conditions'][arm] = {'tasks_passed': sum(row['functional_pass'] for row in cases),
            'tasks_total': len(cases), 'public_groups_passed': sum(row['public_passed'] for row in cases),
            'public_groups_total': 3 * len(cases), 'hidden_groups_passed': sum(row['hidden_passed'] for row in cases),
            'hidden_groups_total': 7 * len(cases), 'calls': sum(row['calls'] for row in cases),
            'generation_seconds': sum(row['process']['elapsed_seconds'] for row in cases),
            'format_failures': sum(row['status'] == 'invalid_code' for row in cases),
            'generation_failures': sum(not row['generation_ok'] for row in cases)}
    common.write_json(output / 'summary.json', summary)
    print(json.dumps(summary, indent=2), flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('stage', choices=('validate', 'prepare', 'run'))
    parser.add_argument('--fixture', type=Path, default=DEFAULT_FIXTURE)
    parser.add_argument('--project', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--prepared', type=Path)
    parser.add_argument('--model', type=Path)
    parser.add_argument('--tokenizer', type=Path)
    parser.add_argument('--serena-python', type=Path)
    parser.add_argument('--context-budget', type=int, default=1500)
    parser.add_argument('--binary', type=Path)
    parser.add_argument('--llama-cli', type=Path)
    parser.add_argument('--model-label', default='unspecified')
    parser.add_argument('--generation-timeout', type=float, default=180)
    parser.add_argument('--arms', nargs='+', choices=ARMS, default=list(ARMS))
    args = parser.parse_args()
    args.project = (args.project or args.fixture.parent / 'project').resolve()
    if len(set(args.arms)) != len(args.arms) or not 1 <= args.context_budget <= 1500:
        parser.error('arms must be unique; context budget must be in1..1500')
    if args.stage == 'validate':
        fixture = load_fixture(args.fixture)
        counter = nav.TokenCounter(args.tokenizer, args.model) if args.tokenizer and args.model else None
        result = validate_fixture(fixture, args.project, new_output(args.output), counter)
        print(json.dumps({key: value for key, value in result.items() if key != 'rows'}, indent=2))
    elif args.stage == 'prepare':
        if not all((args.model, args.tokenizer, args.serena_python)):
            parser.error('prepare requires --model --tokenizer --serena-python')
        prepare(args)
    else:
        if not all((args.prepared, args.model, args.binary, args.llama_cli)):
            parser.error('run requires --prepared --model --binary --llama-cli')
        run(args)


if __name__ == '__main__':
    main()
