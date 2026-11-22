#!/usr/bin/env python3
"""Exercise the actual Cognos runtime/CLI boundary without model inference.

A recording executable reads prompt files while the runtime owns them. The
assertions protect literal code bytes, shell quoting, --no-escape, and cleanup.
The pinned llama.cpp parser's escape default is documented in the research
report. This test does not simulate model quality or load GGUF weights.
"""

import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--binary', type=Path, required=True)
    args = parser.parse_args()
    binary = args.binary.resolve()
    cases = [
        ('python_literals', 'def split(text):\n    return text.split("\\n"), "\\\\", r"\\d+"\n'),
        ('shell_characters', 'Literal text: $HOME `whoami` $(uname) "quoted" \'single\'\n'),
        ('unicode_json', 'Шлях і код: {"path":"C:\\\\temp\\\\new", "line":"\\n", "tab":"\\t"}\n'),
    ]
    with tempfile.TemporaryDirectory(prefix='cognos transport ') as temporary:
        root = Path(temporary)
        cli = root / 'recording cli.py'
        cli.write_text('''#!/usr/bin/env python3
import json, os, pathlib, sys
argv = sys.argv[1:]
prompt = pathlib.Path(argv[argv.index('-f') + 1])
system = pathlib.Path(argv[argv.index('-sysf') + 1])
record = {'argv': argv, 'prompt_path': str(prompt), 'system_path': str(system),
          'prompt_hex': prompt.read_bytes().hex(), 'system_hex': system.read_bytes().hex()}
pathlib.Path(os.environ['COGNOS_TRANSPORT_RECEIPT']).write_text(json.dumps(record))
print('OK')
''', encoding='utf-8')
        cli.chmod(0o700)
        model = root / 'transport-test-q4_k_m.gguf'
        model.write_bytes(b'placeholder; recording CLI never loads this file')
        for name, prompt in cases:
            directory = root/name
            directory.mkdir()
            prompt_path, output, receipt_path = directory/'input.txt', directory/'runtime.json', directory/'receipt.json'
            prompt_path.write_text(prompt, encoding='utf-8')
            env = os.environ.copy()
            env.pop('COGNOS_EVAL_MODE', None)
            env.pop('COGNOS_ACTIVE_ADAPTER', None)
            env.update(COGNOS_REPO_ROOT=str(Path(__file__).resolve().parents[1]),
                       COGNOS_STORAGE_ROOT=str(directory/'storage'),
                       COGNOS_LLAMA_CLI=str(cli), COGNOS_LOCAL_MODEL=str(model),
                       COGNOS_TRANSPORT_RECEIPT=str(receipt_path))
            process = subprocess.run([str(binary), '--arm', 'direct', '--prompt-file', str(prompt_path),
                                      '--output', str(output)], env=env, capture_output=True,
                                     text=True, timeout=15)
            assert process.returncode == 0, (name, process.stderr)
            record = json.loads(receipt_path.read_text())
            response = json.loads(output.read_text())
            assert response['generation_ok'] and response['answer'] == 'OK', (name, response)
            assert bytes.fromhex(record['prompt_hex']) == prompt.encode('utf-8'), name
            assert '--no-escape' in record['argv'], f'{name}: CLI would reinterpret code escapes'
            assert '--escape' not in record['argv'], name
            assert bytes.fromhex(record['system_hex']).startswith(b'You are Cognos,'), name
            assert not Path(record['prompt_path']).exists(), name
            assert not Path(record['system_path']).exists(), name
            print(name + ': prompt bytes, CLI literal mode, quoting and cleanup passed')
    print('runtime_prompt_transport: 3 cases passed; no model inference')


if __name__ == '__main__':
    main()
