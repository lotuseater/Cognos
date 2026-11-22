"""Frozen contract checks; not imported by solver workspaces."""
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

PROJECT = pathlib.Path(".")
RUN_TEMP = None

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

class TracebackCases(ProjectCase):
    def parsers(self, text):
        hook = self.module("src/mcp/error_triage_hook.py")
        server = self.module("src/mcp/wizard_mcp_server.py")
        a = hook._extract_errors(text)
        b = server._parse_errors_from_output(text)
        self.assertEqual(a, b)
        return a

    def test_public_terminal_message(self):
        text = 'Traceback (most recent call last):\n  File "a.py", line 8, in f\n    raise ValueError("bad")\nValueError: bad\n'
        self.assertEqual(self.parsers(text), [{"file":"a.py","line":8,"severity":"error","message":"ValueError: bad"}])

    def test_public_non_python_parity(self):
        text = 'a.cpp:2:3: error: invalid\nb.cpp(7): warning C4101: unused\n'
        rows = self.parsers(text)
        self.assertEqual(len(rows), 2)
        self.assertEqual({x["message"] for x in rows}, {"invalid", "unused"})

    def test_hidden_all_frames_share_terminal(self):
        text = 'Traceback (most recent call last):\n  File "a.py", line 1, in a\n  File "b.py", line 9, in b\nTypeError: mismatch\n'
        rows = self.parsers(text)
        self.assertEqual([(x["file"],x["message"]) for x in rows], [("a.py","TypeError: mismatch"),("b.py","TypeError: mismatch")])

    def test_hidden_chained_tracebacks(self):
        text = 'Traceback (most recent call last):\n  File "a.py", line 1\nKeyError: key\n\nThe above exception was the direct cause of the following exception:\n\nTraceback (most recent call last):\n  File "b.py", line 2\nRuntimeError: wrapped\n'
        self.assertEqual([x["message"] for x in self.parsers(text)], ["KeyError: key","RuntimeError: wrapped"])

    def test_hidden_incomplete_block(self):
        text = 'Traceback (most recent call last):\n  File "a.py", line 4\n    x()\nTraceback (most recent call last):\n  File "b.py", line 5\nValueError: next\n'
        self.assertEqual([x["message"] for x in self.parsers(text)], ["Python traceback","ValueError: next"])

    def test_hidden_orphan_frame(self):
        text = '  File "orphan.py", line 6\nValueError: no header\n'
        self.assertEqual(self.parsers(text)[0]["message"], "Python traceback")

    def test_hidden_indented_source_is_not_terminal(self):
        text = 'Traceback (most recent call last):\n  File "a.py", line 8\n    ValueError: source annotation\n    ^^^^^^^^^^\npkg.CustomError: real reason\n'
        self.assertEqual(self.parsers(text)[0]["message"], "pkg.CustomError: real reason")

    def test_hidden_bare_exceptions(self):
        for name in ["KeyboardInterrupt","SystemExit","GeneratorExit"]:
            with self.subTest(name=name):
                self.assertEqual(self.parsers(f'Traceback (most recent call last):\n  File "a.py", line 2\n{name}\n')[0]["message"], name)

    def test_hidden_full_message_identity(self):
        prefix = "ValueError: " + "same"*16
        blocks = [f'Traceback (most recent call last):\n  File "a.py", line 2\n{prefix}{suffix}\n' for suffix in [" A"," B"," A"]]
        rows = self.parsers("\n".join(blocks))
        self.assertEqual([x["message"] for x in rows], [prefix+" A",prefix+" B"])

    def test_hidden_complete_diagnostic_identity(self):
        rows = self.parsers("a.cpp:2:3: warning: same\na.cpp:2:3: error: same\na.cpp:2:4: error: same\na.cpp:2:3: warning: same\n")
        self.assertEqual(len(rows), 3)
        self.assertEqual([(x["severity"],x["col"]) for x in rows], [("warning",3),("error",3),("error",4)])

    def test_hidden_no_fabricated_location(self):
        self.assertEqual(self.parsers("Traceback (most recent call last):\nValueError: no frames\n"), [])

    def test_hidden_summary_carries_message(self):
        m = self.module("src/mcp/error_triage_hook.py")
        text = 'Traceback (most recent call last):\n  File "sample.py", line 12\nRuntimeError: distinctive final problem\n'
        summary = m._format_summary(m._extract_errors(text), text)
        self.assertIn("sample.py:12", summary)
        self.assertIn("RuntimeError: distinctive final problem", summary)

class SyntaxCases(ProjectCase):
    def run_event(self, tool_input, *, cwd=None, tool="MultiEdit"):
        records = []
        db = types.SimpleNamespace(save_memory=lambda **kw: records.append(kw))
        event = {"tool_name":tool,"tool_input":tool_input}
        if cwd is not None:
            event["cwd"] = str(cwd)
        with mock.patch.dict(sys.modules, {"wizard_db":db}):
            m = self.module("src/mcp/syntax_check_hook.py")
            result = self.call_hook(m, event)
        return m, result, records

    def test_public_checks_second_file(self):
        a=self.file("valid.py","x=1\n"); b=self.file("broken.py","def broken(\n")
        _,r,_=self.run_event({"edits":[{"file_path":str(a)},{"file_path":str(b)}]})
        self.assertIn("broken.py",r["additionalContext"])
        self.assertEqual(r["additionalContext"].count("<syntax-check>"),1)

    def test_public_event_cwd(self):
        self.file("with space/broken.json","{bad")
        _,r,_=self.run_event({"path":"with space/broken.json"},cwd=self.base,tool="Write")
        self.assertIn("broken.json",r["additionalContext"])
        self.assertIn("JSON error",r["additionalContext"])

    def test_hidden_order_top_level_then_edits(self):
        for n in ["a.py","b.json","c.py"]:self.file(n,"{broken" if n.endswith(".json") else "def (\n")
        _,r,_=self.run_event({"path":"a.py","edits":[{"path":"b.json"},{"path":"c.py"}]},cwd=self.base)
        c=r["additionalContext"]; self.assertEqual(c.count("<syntax-check>"),3)
        self.assertLess(c.index("a.py"),c.index("b.json"));self.assertLess(c.index("b.json"),c.index("c.py"))

    def test_hidden_alias_dedup_and_memory(self):
        a=self.file("a.py","def (\n"); (self.base/"sub").mkdir()
        _,r,records=self.run_event({"file_path":"a.py","edits":[{"path":"./a.py"},{"path":"sub/../a.py"},{"path":str(a)}]},cwd=self.base)
        self.assertEqual(r["additionalContext"].count("<syntax-check>"),1)
        self.assertEqual(len(records),1);self.assertIn(str(a.resolve()),records[0]["content"])

    def test_hidden_symlink_dedup(self):
        a=self.file("a.py","def (\n"); link=self.base/"alias.py";link.symlink_to(a)
        _,r,records=self.run_event({"edits":[{"path":str(link)},{"path":str(a)}]})
        self.assertEqual(r["additionalContext"].count("<syntax-check>"),1);self.assertEqual(len(records),1)

    def test_hidden_skip_missing_oversized_unsupported(self):
        huge=self.file("huge.py","x"*200001); txt=self.file("bad.txt","def (\n"); good=self.file("last.json","{no")
        _,r,_=self.run_event({"edits":[{"path":str(self.base/"missing.py")},{"path":str(huge)},{"path":str(txt)},{"path":str(good)}]})
        self.assertEqual(r["additionalContext"].count("<syntax-check>"),1);self.assertIn("last.json",r["additionalContext"])

    def test_hidden_ignore_malformed_edits(self):
        a=self.file("a.py","def (\n")
        _,r,_=self.run_event({"file_path":42,"path":"","edits":[None,1,{},{"path":4},{"file_path":"","path":str(a)}]})
        self.assertIn("a.py",r["additionalContext"])

    def test_hidden_path_key_precedence(self):
        a=self.file("a.py","def (\n");b=self.file("b.py","def (\n")
        _,r,_=self.run_event({"file_path":str(a),"path":str(b),"edits":[{"file_path":str(a),"path":str(b)}]})
        self.assertIn("a.py",r["additionalContext"]);self.assertNotIn("b.py",r["additionalContext"])

    def test_hidden_no_errors_silent(self):
        a=self.file("a.py","x=1\n");b=self.file("b.json",'{"ok":1}')
        _,r,records=self.run_event({"edits":[{"path":str(a)},{"path":str(b)}]})
        self.assertIsNone(r);self.assertEqual(records,[])

    def test_hidden_single_file_and_legacy_helper(self):
        a=self.file("a.py","def (\n")
        m,r,_=self.run_event({"file_path":str(a)},tool="Edit")
        self.assertTrue(r["additionalContext"].startswith("<syntax-check>\nERROR in a.py:\n"))
        self.assertEqual(m._extract_file_path({"edits":[{"path":"old.py"}]}),"old.py")

    def test_hidden_source_not_executed(self):
        marker=self.base/"should_not_exist";a=self.file("a.py",f"from pathlib import Path\nPath({str(marker)!r}).write_text('bad')\n")
        _,r,_=self.run_event({"path":str(a)})
        self.assertIsNone(r);self.assertFalse(marker.exists());self.assertFalse((self.base/"__pycache__").exists())

    def test_hidden_persistence_failure_still_outputs(self):
        a=self.file("a.py","def (\n")
        db=types.SimpleNamespace(save_memory=mock.Mock(side_effect=RuntimeError("offline")))
        with mock.patch.dict(sys.modules,{"wizard_db":db}):
            m=self.module("src/mcp/syntax_check_hook.py")
            r=self.call_hook(m,{"tool_name":"Write","tool_input":{"path":str(a)}})
        self.assertIn("SyntaxError",r["additionalContext"])

class PrefetchCases(ProjectCase):
    def hook(self, paths, *, mode="files_with_matches", pattern="mark"):
        m=self.module("src/mcp/grep_prefetch_hook.py");m.tool_cache=None
        r=self.call_hook(m,{"tool_name":"Grep","tool_input":{"path":str(self.base),"output_mode":mode,"pattern":pattern},"tool_response":{"stdout":"\n".join(paths)}})
        return m,r

    def test_public_aliases_count_once(self):
        self.file("a.py","mark\n");(self.base/"sub").mkdir()
        _,r=self.hook(["a.py","./a.py","sub/../a.py"])
        self.assertIn("Auto-prefetched 1 of 1",r["additionalContext"]);self.assertEqual(r["additionalContext"].count("<grep-prefetch "),1)

    def test_public_skipped_files_do_not_take_slots(self):
        self.file("skip.png","x");self.file("a.py","mark A\n");self.file("b.py","mark B\n");self.file("c.py","mark C\n")
        _,r=self.hook(["skip.png","a.py","b.py","c.py"])
        self.assertIn("Auto-prefetched 3 of 4",r["additionalContext"]);self.assertIn("mark C",r["additionalContext"])

    def test_hidden_parse_real_paths_and_symlinks(self):
        a=self.file("a.py");link=self.base/"alias.py";link.symlink_to(a)
        m=self.module("src/mcp/grep_prefetch_hook.py")
        self.assertEqual(m._parse_match_paths(f"{link}\n./a.py\n{a}\n",str(self.base)),[str(a.resolve())])

    def test_hidden_empty_and_large_do_not_consume_slots(self):
        self.file("empty.py","");self.file("large.py","x"*200001)
        for n in ["a.py","b.py","c.py"]:self.file(n,"mark "+n+"\n")
        _,r=self.hook(["empty.py","large.py","a.py","b.py","c.py"])
        self.assertIn("Auto-prefetched 3 of 5",r["additionalContext"])

    def test_hidden_guard_counts_skipped_existing_files(self):
        paths=[]
        for i in range(6):
            n=f"{i}.png" if i<3 else f"{i}.py";self.file(n,"mark\n");paths.append(n)
        _,r=self.hook(paths);self.assertIsNone(r)

    def test_hidden_guard_after_alias_dedup(self):
        for i in range(3):self.file(f"{i}.py","mark\n")
        _,r=self.hook(["0.py","./0.py","1.py","./1.py","2.py","./2.py"])
        self.assertIn("Auto-prefetched 3 of 3",r["additionalContext"])

    def test_hidden_first_seen_order(self):
        for n in ["a.py","b.py","c.py","d.py"]:self.file(n,"mark "+n+"\n")
        _,r=self.hook(["c.py","a.py","d.py","b.py"]);c=r["additionalContext"]
        self.assertLess(c.index('file="c.py"'),c.index('file="a.py"'));self.assertLess(c.index('file="a.py"'),c.index('file="d.py"'));self.assertNotIn('file="b.py"',c)

    def test_hidden_missing_and_summary_lines(self):
        self.file("a.py","mark\n");self.file("b.py","mark\n")
        _,r=self.hook(["Found 3 files","missing.py","","a.py","b.py"])
        self.assertIn("Auto-prefetched 2 of 2",r["additionalContext"])

    def test_hidden_case_sensitive_distinct_files(self):
        self.file("A.py","mark upper\n");self.file("a.py","mark lower\n")
        _,r=self.hook(["A.py","a.py"]);self.assertIn("Auto-prefetched 2 of 2",r["additionalContext"])

    def test_hidden_read_failures_do_not_consume_slots(self):
        for n in ["a.py","b.py","c.py","d.py"]:self.file(n,"mark\n")
        m=self.module("src/mcp/grep_prefetch_hook.py");m.tool_cache=None;original=m._cached_or_read_snippet
        def reader(path,pattern,cwd):
            return (None,False) if pathlib.Path(path).name=="a.py" else original(path,pattern,cwd)
        with mock.patch.object(m,"_cached_or_read_snippet",side_effect=reader):
            r=self.call_hook(m,{"tool_name":"Grep","tool_input":{"path":str(self.base),"output_mode":"files_with_matches"},"tool_response":{"stdout":"a.py\nb.py\nc.py\nd.py"}})
        self.assertIn("Auto-prefetched 3 of 4",r["additionalContext"])

    def test_hidden_canonical_cache_paths(self):
        a=self.file("a.py","mark\n"); link=self.base/"alias.py";link.symlink_to(a)
        m=self.module("src/mcp/grep_prefetch_hook.py");seen=[]
        def read(path,pattern,cwd):seen.append(path);return "mark\n",True
        with mock.patch.object(m,"_cached_or_read_snippet",side_effect=read):
            r=self.call_hook(m,{"tool_name":"Grep","tool_input":{"path":str(self.base)},"tool_response":{"stdout":"alias.py\na.py"}})
        self.assertEqual(seen,[str(a.resolve())]);self.assertIn("reused cached",r["additionalContext"])

    def test_hidden_content_mode_stays_silent(self):
        self.file("a.py","mark\n");_,r=self.hook(["a.py"],mode="content");self.assertIsNone(r)

class DigestCases(ProjectCase):
    def summary(self, lines, **kw):
        m=self.module("scripts/run_with_digest.py");p=self.file("log.txt","\n".join(lines)+"\n")
        return m.summarize_log(p,**kw),p

    def test_public_late_error_displaces_passes(self):
        r,_=self.summary(["ok first","build target","passed second","error: late fault"],max_signals=2)
        self.assertEqual(r["signals"],["error: late fault","ok first"])

    def test_public_priority_and_stable_ties(self):
        r,_=self.summary(["warning: early","error: A","FAILED tests/a.py::a","warning: late","ok"],max_signals=5)
        self.assertEqual(r["signals"],["error: A","FAILED tests/a.py::a","warning: early","warning: late","ok"])

    def test_hidden_counts_include_evicted_repeated_lines(self):
        r,_=self.summary(["ok","ok","warning: w","error: e","error: e"],max_signals=1)
        self.assertEqual(r["signals"],["error: e"]);self.assertEqual(r["signal_counts"]["passes"],2);self.assertEqual(r["signal_counts"]["errors"],2);self.assertEqual(r["signal_counts"]["warnings"],1)

    def test_hidden_zero_budget(self):
        r,_=self.summary(["error: e"],max_signals=0);self.assertEqual(r["signals"],[]);self.assertEqual(r["signal_counts"]["errors"],1)

    def test_hidden_negative_budget(self):
        r,_=self.summary(["error: e"],max_signals=-2);self.assertEqual(r["signals"],[])

    def test_hidden_collapsed_duplicate(self):
        r,_=self.summary(["warning:   same","ok","warning:\t same","error: e"],max_signals=8)
        self.assertEqual(r["signals"],["error: e","warning: same","ok"])

    def test_hidden_strongest_category(self):
        r,_=self.summary(["warning: but error: failure","warning: standalone","passed"],max_signals=2)
        self.assertEqual(r["signals"],["warning: but error: failure","warning: standalone"])

    def test_hidden_build_only_last(self):
        r,_=self.summary(["build target","ok","warning: w","failed: bad","tests suite"],max_signals=5)
        self.assertEqual(r["signals"],["failed: bad","warning: w","ok","build target","tests suite"])

    def test_hidden_hash_and_line_metadata(self):
        r,p=self.summary(["neutral","ok","warning: w","error: e"],max_signals=1)
        data=p.read_bytes();self.assertEqual(r["sha256"],hashlib.sha256(data).hexdigest());self.assertEqual(r["byte_count"],len(data));self.assertEqual(r["line_count"],4)
        self.assertEqual(r["head"],["neutral","ok","warning: w"]);self.assertEqual(r["tail"],["ok","warning: w","error: e"])

    def test_hidden_files_independent_of_signal_priority(self):
        r,_=self.summary(["build src/first.py","warning: src/second.py","error: src/last.py"],max_signals=1,max_files=2)
        self.assertEqual(r["files"],["src/first.py","src/second.py"]);self.assertEqual(r["signals"],["error: src/last.py"])

    def test_hidden_display_cap_and_neutral_lines(self):
        line="error: "+"z"*300;r,_=self.summary(["neutral words",line],max_signals=4)
        self.assertEqual(r["signals"],[line[:220]])

    def test_hidden_missing_file(self):
        m=self.module("scripts/run_with_digest.py");r=m.summarize_log(self.base/"missing")
        self.assertFalse(r["exists"]);self.assertEqual(r["signals"],[]);self.assertEqual(r["sha256"],"")

class SelectionCases(ProjectCase):
    def select(self, changes, mappings):
        m=self.module("src/mcp/smart_test_select.py");p=self.file("mapping.json",json.dumps({"mappings":mappings}))
        return m.select_tests(str(self.base),changed_files=changes,map_path=str(p))

    def test_public_duplicate_source_identity(self):
        r=self.select(["./src/a.py","src\\a.py","src/a.py"],{"src/a.py":["tests/test_a.py"]})
        self.assertEqual(r["changed_files"],["./src/a.py"]);self.assertEqual(r["tests"],[{"test_file":"tests/test_a.py","triggered_by":["./src/a.py"]}]);self.assertEqual(r["confidence"],1.0)

    def test_public_self_test_is_covered(self):
        r=self.select(["tests/unit/test_a.py"],{})
        self.assertEqual(r["unmapped_files"],[]);self.assertEqual(r["confidence"],1.0);self.assertEqual(r["test_count"],1)

    def test_hidden_merge_source_alias_mappings(self):
        r=self.select(["src/a.py"],{"./src/a.py":["./tests/a.py"],"src\\a.py":["tests/b.py","tests\\a.py"]})
        self.assertEqual([x["test_file"] for x in r["tests"]],["tests/a.py","tests/b.py"])

    def test_hidden_target_dedup_sources_stable(self):
        r=self.select(["b.py","a.py","./b.py"],{"a.py":["tests/t.py","./tests/t.py"],"b.py":["tests\\t.py"]})
        self.assertEqual(r["tests"],[{"test_file":"tests/t.py","triggered_by":["b.py","a.py"]}])

    def test_hidden_false_substring_tests_excluded(self):
        r=self.select(["src/latest.py","src/contest.py","testing/helper.py"],{})
        self.assertEqual(r["tests"],[]);self.assertEqual(r["confidence"],0.0);self.assertEqual(len(r["unmapped_files"]),3)

    def test_hidden_self_test_patterns(self):
        changes=["checks/test_alpha.py","checks/beta_test.cpp","test/asset.json","src/tests/util.py"]
        r=self.select(changes,{})
        self.assertEqual(r["test_count"],4);self.assertEqual(r["confidence"],1.0);self.assertEqual(r["unmapped_files"],[])

    def test_hidden_self_test_adds_to_mapping(self):
        r=self.select(["test_a.py"],{"test_a.py":["tests/integration.py"]})
        self.assertEqual([x["test_file"] for x in r["tests"]],["test_a.py","tests/integration.py"])

    def test_hidden_mixed_distinct_coverage(self):
        r=self.select(["a.py","./a.py","tests/t.py","readme.md"],{"a.py":["tests/a.py"]})
        self.assertEqual(r["confidence"],0.67);self.assertEqual(r["unmapped_files"],["readme.md"])
        self.assertIn("3 changed files",r["message"]);self.assertIn("(1 unmapped)",r["message"])

    def test_hidden_case_sensitive(self):
        r=self.select(["A.py","a.py"],{"a.py":["tests/a.py"]})
        self.assertEqual(r["unmapped_files"],["A.py"]);self.assertEqual(r["confidence"],0.5)

    def test_hidden_parent_components_retained(self):
        r=self.select(["src/../a.py","a.py"],{"a.py":["tests/a.py"]})
        self.assertEqual(r["changed_files"],["src/../a.py","a.py"]);self.assertEqual(r["unmapped_files"],["src/../a.py"])

    def test_hidden_no_changes(self):
        r=self.select([],{})
        self.assertEqual(r,{"status":"no_changes","tests":[],"confidence":1.0,"message":"No changed files detected."})

    def test_hidden_input_unchanged_and_first_representative(self):
        changes=["/src//./a.py/","src/a.py","z.py"];original=list(changes)
        r=self.select(changes,{"src/a.py":["tests/t.py"]})
        self.assertEqual(changes,original);self.assertEqual(r["changed_files"],["/src//./a.py/","z.py"])
        self.assertEqual(r["tests"][0]["triggered_by"],["/src//./a.py/"])

class DedupCases(ProjectCase):
    def dedup(self):
        m=self.module("src/mcp/hooks/hook_output_dedup.py");m._CACHE_PATH=self.base/"cache.json"
        return m

    def test_public_scope_isolation(self):
        m=self.dedup()
        self.assertTrue(m.should_emit("h","x",scope="one"));self.assertTrue(m.should_emit("h","x",scope="two"));self.assertFalse(m.should_emit("h","x",scope="one"))

    def test_public_clock_rollback(self):
        m=self.dedup()
        with mock.patch.object(m.time,"time",return_value=100):self.assertTrue(m.should_emit("h","x"))
        with mock.patch.object(m.time,"time",return_value=99):self.assertTrue(m.should_emit("h","x"))

    def test_hidden_pair_key_collisions(self):
        m=self.dedup()
        pairs=[("a:b","c"),("a","b:c"),('["x","y"]',""),("x","y"),("h",""),("h","A"),("h","a")]
        for h,s in pairs:self.assertTrue(m.should_emit(h,"x",scope=s))
        for h,s in pairs:self.assertFalse(m.should_emit(h,"x",scope=s))

    def test_hidden_reset_exact_pair(self):
        m=self.dedup()
        for h,s in [("h","a"),("h","b"),("k","a")]:m.should_emit(h,"x",scope=s)
        m.reset("h",scope="a")
        self.assertTrue(m.should_emit("h","x",scope="a"));self.assertFalse(m.should_emit("h","x",scope="b"));self.assertFalse(m.should_emit("k","x",scope="a"))

    def test_hidden_reset_hook_all_scopes(self):
        m=self.dedup()
        for h,s in [("h",""),("h","a"),("k","a")]:m.should_emit(h,"x",scope=s)
        m.reset("h")
        self.assertTrue(m.should_emit("h","x"));self.assertTrue(m.should_emit("h","x",scope="a"));self.assertFalse(m.should_emit("k","x",scope="a"))

    def test_hidden_reset_scope_all_hooks(self):
        m=self.dedup()
        for h,s in [("h",""),("k",""),("h","a")]:m.should_emit(h,"x",scope=s)
        m.reset(scope="")
        self.assertTrue(m.should_emit("h","x"));self.assertTrue(m.should_emit("k","x"));self.assertFalse(m.should_emit("h","x",scope="a"))
        m.reset();self.assertTrue(m.should_emit("h","x",scope="a"))

    def test_hidden_legacy_state(self):
        m=self.dedup();m._CACHE_PATH.write_text(json.dumps({"h":{"sha8":m._sha8("x"),"ts":100,"content_len":1}}))
        with mock.patch.object(m.time,"time",return_value=110):
            self.assertFalse(m.should_emit("h","x"));self.assertTrue(m.should_emit("h","x",scope="other"));self.assertFalse(m.should_emit("h","x"))

    def test_hidden_nonpositive_ttl(self):
        m=self.dedup()
        with mock.patch.object(m.time,"time",return_value=100):
            self.assertTrue(m.should_emit("h","x",ttl_seconds=0));self.assertTrue(m.should_emit("h","x",ttl_seconds=0))
            self.assertTrue(m.should_emit("h","x",ttl_seconds=-1));self.assertFalse(m.should_emit("h","x",ttl_seconds=10))

    def test_hidden_suppression_does_not_refresh(self):
        m=self.dedup()
        with mock.patch.object(m.time,"time",return_value=100):self.assertTrue(m.should_emit("h","x",ttl_seconds=10))
        with mock.patch.object(m.time,"time",return_value=108):self.assertFalse(m.should_emit("h","x",ttl_seconds=10))
        with mock.patch.object(m.time,"time",return_value=111):self.assertTrue(m.should_emit("h","x",ttl_seconds=10))

    def test_hidden_capacity_across_pairs(self):
        m=self.dedup()
        for i in range(m.MAX_HOOKS_TRACKED+1):
            with mock.patch.object(m.time,"time",return_value=100+i):self.assertTrue(m.should_emit("same","x",scope=str(i)))
        with mock.patch.object(m.time,"time",return_value=150):
            self.assertFalse(m.should_emit("same","x",scope=str(m.MAX_HOOKS_TRACKED)))
            self.assertTrue(m.should_emit("same","x",scope="0"))

    def test_hidden_disabled_empty_do_not_write(self):
        m=self.dedup()
        with mock.patch.dict(os.environ,{"WIZARD_HOOK_DEDUP_DISABLE":"1"}):self.assertTrue(m.should_emit("h","x",scope="a"))
        self.assertTrue(m.should_emit("h","",scope="a"));self.assertFalse(m._CACHE_PATH.exists())

    def test_hidden_malformed_state_fail_open(self):
        m=self.dedup()
        for content in ["not json","[]",'{"h":42}']:
            m._CACHE_PATH.write_text(content)
            self.assertTrue(m.should_emit("h","x",scope="a"))
        with mock.patch.object(m,"_save",side_effect=OSError("read only")):
            self.assertTrue(m.should_emit("other","x",scope="b"))

CASE_CLASSES = {
    "traceback_terminal_messages": TracebackCases,
    "syntax_multiedit_paths": SyntaxCases,
    "prefetch_canonical_budget": PrefetchCases,
    "digest_severity_budget": DigestCases,
    "test_selection_identity": SelectionCases,
    "scoped_hook_dedup": DedupCases,
}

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

if __name__=="__main__":
    raise SystemExit(main())
