# Repair a deterministic reachable build planner

Fix manifest validation and dependency scheduling. Workflow evidence contains an actual candidate execution, an exact duplicate record and a derived summary of that same run; these are not independent validations. No production receipt or evidence evaluator is requested.

This is newly authored, repository-style benchmark code inspired by reviewed engineering ideas. It is not an upstream bug report or an execution of the source application.

## Contract

**R1.** Input modules is a list of named modules with deps(default[]) and enabled(defaulttrue), plus targets. Return {order:[module names],error:null} for a valid reachable build. Every dependency precedes its dependents.

**R2.** At every topological step choose the lexically smallest currently-ready module. This is global ready-set ordering, independent of target, module and dependency input order.

**R3.** Build only the transitive closure of requested targets. Unrelated modules are not included in order.

**R4.** Repeated targets and repeated dependencies are deduplicated, and shared dependencies are built once.

**R5.** A dependency cycle in the reachable closure returns {order:[],error:cycle}; no partial build order may escape.

**R6.** Any unknown requested target or reachable dependency returns empty order with unknown_module. An unknown dependency in an unvisited module does not affect the chosen build.

**R7.** Each module must be a dictionary with a nonempty string name, a list of nonempty string deps and an exact boolean enabled when present. Invalid records produce invalid_module. Duplicate names anywhere produce duplicate_module before traversal.

**R8.** A disabled target or reachable dependency returns empty order and disabled_module; it is never silently omitted while its dependent is scheduled.

**R9.** Unreachable cycles and disabled modules do not invalidate an otherwise valid build; validation of module record structure/duplicate names remains global.

**R10.** Empty targets produce a successful empty order after module-record validation. Independent ready roots are ordered lexically and input collections are not mutated.

## Editing and verification

Preserve the CLI interface and JSON/line output shapes. You may edit the supplied production files and add local production helpers; do not modify controlling checks or workflow assets. The project uses only the Python standard library. No network, package installation, live service or model is needed. Run the provided public checker with python public_check.py --project project (or the controller-supplied equivalent paths). Three public requirement groups and seven private groups use this same contract. The private groups are unavailable during the trial. Workflow assets, when present, are shared evidence; their execution receipts describe only the exact bytes/checks recorded, not overall correctness.
