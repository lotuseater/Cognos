#!/usr/bin/env python3
"""Controller-only final grader; never placed under solver roots."""
from __future__ import annotations
import importlib.util
import pathlib
import sys
path=pathlib.Path(__file__).resolve().parents[1]/"tests/fixtures/codex_agent_tasks/private/contract_checks.py"
spec=importlib.util.spec_from_file_location("_codex_contract_grader",path)
module=importlib.util.module_from_spec(spec)
sys.modules[spec.name]=module
spec.loader.exec_module(module)
if __name__=="__main__":
    raise SystemExit(module.main())
