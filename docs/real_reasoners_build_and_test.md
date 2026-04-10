# Real SWI-Prolog + ProbLog integration

This repo now requires real SWI-Prolog embedding and a real ProbLog Python package.

## What changed

- `Consciousness -> TeamOrchestrator -> Reviewer` now uses:
  - a real embedded `PrologBridge` built on `SWI-Prolog.h`
  - a real `ProbLogBridge` that calls a Python helper using the installed `problog` package
- `CMakeLists.txt` hard-fails at configure time if:
  - `swipl` is not found
  - SWI-Prolog CMake metadata is not found
  - the chosen Python interpreter cannot import `problog`
- `tests/roadmap_smoke.cpp` now includes:
  - a recursive SWI-Prolog test
  - a ProbLog inference test
  - a ProbLog action-risk test

## Windows configure and build

Open a terminal where:
- SWI-Prolog is on `PATH`
- the Python environment with `problog` is active, or pass its interpreter explicitly

Example PowerShell commands:

```powershell
cmake -S . -B build -DPython3_EXECUTABLE="C:/path/to/.venv/Scripts/python.exe"
cmake --build build --config Release
ctest --test-dir build -C Release --output-on-failure
```

If `swipl` is not on `PATH`, add `C:/Program Files/swipl/bin` first.

## macOS configure and build

Install SWI-Prolog with Homebrew:

```bash
brew install swi-prolog
```

Use a Python environment that can import `problog`, then point CMake at that
interpreter explicitly:

```bash
python3 -m venv ~/.venvs/cognos
~/.venvs/cognos/bin/python -m pip install --upgrade pip
~/.venvs/cognos/bin/python -m pip install problog

cmake -S . -B build -DPython3_EXECUTABLE="$HOME/.venvs/cognos/bin/python"
cmake --build build
ctest --test-dir build --output-on-failure
```

`CMakeLists.txt` now keeps the SWI-Prolog runtime artifact copy checks
Windows-only, so macOS and Linux builds do not fail looking for `.dll` files.

## Runtime notes

- `PrologBridge` creates an isolated Prolog module per bridge instance.
- Unknown predicates are configured to fail instead of throwing, which keeps plan validation deterministic.
- `ProbLogBridge` writes a temporary model file, invokes `tools/problog_bridge.py`, and reads the TSV results back into C++.
- The reviewer combines symbolic checks, `BeliefEngine`, and ProbLog action assessment before allowing risky steps.
