"""Public contract checks; portable and independent of root conftest.py."""
from __future__ import annotations
import argparse
import contextlib
import hashlib
import importlib.util
import io
import json
import os
import pathlib
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

PROJECT=pathlib.Path(".")
RUN_TEMP=None

class ProjectCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="codex_contract_")
        self.base = pathlib.Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def module(self, rel):
        parent = PROJECT / "src" / "mcp"
        for p in [parent, parent / "hooks", PROJECT / "scripts"]:
            if str(p) not in sys.path:
                sys.path.insert(0, str(p))
        name = "_codex_trial_" + rel.replace("/", "_").replace(".", "_") + "_" + self._testMethodName
        spec = importlib.util.spec_from_file_location(name, PROJECT / rel)
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
        return module

    def file(self, name, data="x\n"):
        path = self.base / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(data, bytes):
            path.write_bytes(data)
        else:
            path.write_text(data, encoding="utf-8")
        return path

    def call_hook(self, module, event):
        out = io.StringIO()
        err = io.StringIO()
        with mock.patch.object(module.sys, "stdin", io.StringIO(json.dumps(event))), \
             mock.patch.object(module.sys, "stdout", out), \
             mock.patch.object(module.sys, "stderr", err):
            try:
                module.main()
            except SystemExit as exc:
                self.assertIn(exc.code, (None, 0))
        text = out.getvalue().strip()
        return json.loads(text) if text else None

class JsonResult(unittest.TestResult):
    def __init__(self):
        super().__init__()
        self.groups=[]
    def addSuccess(self,test):
        super().addSuccess(test);self.groups.append({"name":test._testMethodName,"passed":True})
    def addFailure(self,test,err):
        super().addFailure(test,err);self.groups.append({"name":test._testMethodName,"passed":False,"detail":self._exc_info_to_string(err,test)})
    def addError(self,test,err):
        super().addError(test,err);self.groups.append({"name":test._testMethodName,"passed":False,"detail":self._exc_info_to_string(err,test)})
    def addSubTest(self,test,subtest,err):
        super().addSubTest(test,subtest,err)
        if err is not None:
            name=test._testMethodName
            row=next((x for x in self.groups if x["name"]==name),None)
            detail=self._exc_info_to_string(err,test)
            if row is None:self.groups.append({"name":name,"passed":False,"detail":detail})
            else:row["detail"] += detail

def main(task=None, public_only=False):
    global PROJECT,RUN_TEMP
    parser=argparse.ArgumentParser()
    parser.add_argument("--project",required=True)
    parser.add_argument("--task",choices=sorted(CASE_CLASSES),required=task is None)
    parser.add_argument("--result")
    args=parser.parse_args()
    PROJECT=pathlib.Path(args.project).resolve()
    task=task or args.task
    RUN_TEMP=tempfile.TemporaryDirectory(prefix="codex_grader_run_")
    os.environ["WIZARD_TOOL_CACHE_DIR"]=str(pathlib.Path(RUN_TEMP.name)/"cache")
    os.environ["WIZARD_DB"]=str(pathlib.Path(RUN_TEMP.name)/"wizard.db")
    os.environ.pop("WIZARD_HOOK_DEDUP_DISABLE",None)
    names=unittest.defaultTestLoader.getTestCaseNames(CASE_CLASSES[task])
    if public_only:names=[n for n in names if n.startswith("test_public_")]
    suite=unittest.TestSuite(CASE_CLASSES[task](n) for n in names)
    result=JsonResult();started=time.perf_counter();suite.run(result)
    report={"task":task,"project":str(PROJECT),"public_only":public_only,"groups_passed":sum(x["passed"] for x in result.groups),"groups_total":len(result.groups),"fully_passing":result.wasSuccessful(),"elapsed_seconds":time.perf_counter()-started,"groups":result.groups}
    if args.result:pathlib.Path(args.result).write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps(report,indent=2))
    RUN_TEMP.cleanup()
    return 0 if result.wasSuccessful() else 1

class TracebackCases(ProjectCase):

    def parsers(self, text):
        hook = self.module('src/mcp/error_triage_hook.py')
        server = self.module('src/mcp/wizard_mcp_server.py')
        a = hook._extract_errors(text)
        b = server._parse_errors_from_output(text)
        self.assertEqual(a, b)
        return a

    def test_public_terminal_message(self):
        text = 'Traceback (most recent call last):\n  File "a.py", line 8, in f\n    raise ValueError("bad")\nValueError: bad\n'
        self.assertEqual(self.parsers(text), [{'file': 'a.py', 'line': 8, 'severity': 'error', 'message': 'ValueError: bad'}])

    def test_public_non_python_parity(self):
        text = 'a.cpp:2:3: error: invalid\nb.cpp(7): warning C4101: unused\n'
        rows = self.parsers(text)
        self.assertEqual(len(rows), 2)
        self.assertEqual({x['message'] for x in rows}, {'invalid', 'unused'})

CASE_CLASSES={'traceback_terminal_messages':TracebackCases}

if __name__=="__main__":
    raise SystemExit(main(task='traceback_terminal_messages',public_only=True))
