#!/usr/bin/env python3
"""Batch actual Serena read-only symbol tools; no model inference or editing.

Run with the virtualenv containing the pinned Serena source. The project must
contain only the public retrieval corpus, with a .serena/project.yml selecting
languages: [python] (Pyright) and read_only: true. Keep hidden tests elsewhere.
Serena writes its ordinary project metadata/cache; it does not alter code here.

Example:
  <serena-venv>/bin/python tools/serena_context_probe.py \
      --project /absolute/public-corpus --requests requests.json \
      --output /absolute/new-context.json --state-dir /absolute/serena-state

requests.json is a list, for example:
  [{"tool": "find_symbol", "arguments": {
    "name_path_pattern": "normalize", "relative_path": "jobs/example.py",
    "include_body": true, "max_answer_chars": 4000}}]

Supported tools: get_symbols_overview, find_symbol,
find_referencing_symbols, find_declaration. Tool results are retained verbatim
and, when JSON, parsed separately. Context selection and budget enforcement are
the experiment controller's responsibility. Use an outer process-group watchdog
as well as this adapter's deadline, so a defective language server cannot linger.
"""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import logging
import os
from pathlib import Path
import subprocess
import time


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--project", type=Path, required=True, help="public-source-only project root")
    parser.add_argument("--requests", type=Path, required=True, help="JSON list of read-only tool requests")
    parser.add_argument("--output", type=Path, required=True, help="new JSON result path; never overwritten")
    parser.add_argument("--state-dir", type=Path, required=True, help="isolated Serena user state directory")
    parser.add_argument("--tool-timeout", type=float, default=15, help="maximum seconds per tool (default15)")
    parser.add_argument("--total-timeout", type=float, default=120, help="batch deadline, excluding <=5s cleanup")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("output must be a new path")
    if not (args.project / ".serena/project.yml").is_file():
        parser.error("project needs .serena/project.yml with languages and read_only: true")
    if not 0 < args.tool_timeout <= 30 or not 0 < args.total_timeout <= 300:
        parser.error("tool timeout must be in (0,30], total timeout in (0,300] seconds")
    requests = json.loads(args.requests.read_text(encoding="utf-8"))
    allowed = {"get_symbols_overview", "find_symbol", "find_referencing_symbols", "find_declaration"}
    if not isinstance(requests, list) or not 1 <= len(requests) <= 128:
        parser.error("requests must be a list of 1..128 tool calls")
    if any(not isinstance(call, dict) or call.get("tool") not in allowed or
           not isinstance(call.get("arguments"), dict) for call in requests):
        parser.error("only supported read-only symbol requests are allowed")

    # Set paths before importing Serena: some module-level objects resolve them.
    os.environ["SERENA_HOME"] = str(args.state_dir.resolve())
    os.environ["SERENA_USAGE_REPORTING"] = "false"
    import serena
    from serena.agent import SerenaAgent
    from serena.config.serena_config import SerenaConfig
    from serena.tools.symbol_tools import (
        FindDeclarationTool, FindReferencingSymbolsTool, FindSymbolTool, GetSymbolsOverviewTool,
    )
    classes = {"get_symbols_overview": GetSymbolsOverviewTool, "find_symbol": FindSymbolTool,
               "find_referencing_symbols": FindReferencingSymbolsTool,
               "find_declaration": FindDeclarationTool}
    source_root = Path(serena.__file__).resolve().parents[2]
    source_commit = None
    try:
        source_commit = subprocess.check_output(
            ["git", "-C", str(source_root), "rev-parse", "HEAD"],
            text=True, stderr=subprocess.DEVNULL, timeout=2).strip()
    except (OSError, subprocess.SubprocessError):
        pass
    started = time.monotonic()
    deadline = started + args.total_timeout

    def remaining_timeout() -> float:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("Serena batch deadline reached")
        return min(args.tool_timeout, remaining)

    report = {"schema_version": 1, "backend": "actual_serena_python_api_lsp",
              "serena_version": importlib.metadata.version("serena-agent"),
              "serena_source_root": str(source_root), "serena_source_commit": source_commit,
              "project": str(args.project.resolve()), "calls": [], "inference_calls": 0}
    agent = None
    try:
        config = SerenaConfig(gui_log_window=False, web_dashboard=False,
                              web_dashboard_open_on_launch=False,
                              tool_timeout=args.tool_timeout, log_level=logging.WARNING)
        agent = SerenaAgent(project=str(args.project.resolve()), serena_config=config)
        # Activation queues LSP initialization. Use the same ordered executor as
        # the MCP integration, rather than racing the background startup.
        agent.issue_task(lambda: None, name="startup barrier").result(timeout=remaining_timeout())
        report["languages"] = [language.value for language in agent.get_active_lsp_languages()]
        report["startup_seconds"] = time.monotonic() - started
        for request in requests:
            call_started = time.monotonic()
            tool = agent.get_tool(classes[request["tool"]])
            record = dict(request)
            try:
                timeout = remaining_timeout()
                raw = agent.issue_task(
                    lambda current_tool=tool, arguments=dict(request["arguments"]): current_tool.apply(**arguments),
                    name=request["tool"], timeout=timeout).result(timeout=timeout)
                record.update(ok=True, raw=raw)
                try:
                    record["parsed"] = json.loads(raw)
                except (ValueError, TypeError):
                    record["parsed"] = None
            except Exception as error:
                record.update(ok=False, error=type(error).__name__ + ": " + str(error))
            record["elapsed_seconds"] = time.monotonic() - call_started
            report["calls"].append(record)
            if not record["ok"]:
                break  # Do not queue further work behind a timed-out LSP call.
    except Exception as error:
        report["initialization_error"] = type(error).__name__ + ": " + str(error)
    finally:
        if agent is not None:
            agent.on_shutdown(timeout=5)
        report["elapsed_seconds"] = time.monotonic() - started
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return 0 if len(report["calls"]) == len(requests) and all(c["ok"] for c in report["calls"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
