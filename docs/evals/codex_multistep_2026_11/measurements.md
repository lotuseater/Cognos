# Multistep Codex measurements

Generated from the frozen assessment. Output counts are exact o200k_base counts of recorded canonical authored payloads, not native/provider usage. Times are sums of measured agent-stage clocks, not parallel end-to-end latency.

## Condition totals

| Family / condition | Functional tasks | Integrity-valid tasks | Requirement groups | Recorded output tokens | Summed seconds |
| --- | ---: | ---: | ---: | ---: | ---: |
| handoff / generic | 4/4 | 4/4 | 96/96 | 65,378 | 2,155.480 |
| handoff / structured | 4/4 | 4/4 | 96/96 | 69,049 | 2,189.420 |
| navigation / evidence | 4/4 | 4/4 | 84/84 | 34,126 | 1,004.430 |
| navigation / graphify | 4/4 | 4/4 | 84/84 | 27,537 | 911.417 |
| navigation / ordinary | 4/4 | 4/4 | 84/84 | 28,518 | 998.337 |
| navigation / serena | 4/4 | 3/4 | 84/84 | 29,930 | 1,083.718 |

Handoff totals charge each actual shared draft, corresponding note attempt and continuation. Both policy totals include the same four drafts and must not be added to infer physical cost.

## Every primary final outcome

| Task | Repetition | Condition | Groups | Stage output tokens | Stage seconds | Integrity | Treatment delivered |
| --- | ---: | --- | ---: | ---: | ---: | --- | --- |
| field_sync | 1 | generic | 24/24 | 7,151 | 203.899 | True | False |
| field_sync | 1 | structured | 24/24 | 8,020 | 216.944 | True | False |
| field_sync | 2 | generic | 24/24 | 7,892 | 233.265 | True | False |
| field_sync | 2 | structured | 24/24 | 8,929 | 258.037 | True | False |
| lease_workflows | 1 | generic | 24/24 | 8,724 | 272.973 | True | False |
| lease_workflows | 1 | structured | 24/24 | 8,206 | 223.787 | True | False |
| lease_workflows | 2 | generic | 24/24 | 6,919 | 247.010 | True | False |
| lease_workflows | 2 | structured | 24/24 | 8,200 | 253.715 | True | False |
| graph_snapshot_query | 1 | evidence | 20/20 | 8,644 | 248.330 | True | True |
| graph_snapshot_query | 2 | evidence | 20/20 | 7,677 | 228.663 | True | True |
| graph_snapshot_query | 1 | graphify | 20/20 | 6,491 | 240.073 | True | True |
| graph_snapshot_query | 1 | serena | 20/20 | 6,668 | 289.571 | True | True |
| graph_snapshot_query | 1 | ordinary | 20/20 | 6,869 | 228.979 | True | True |
| graph_snapshot_query | 2 | graphify | 20/20 | 6,589 | 211.756 | True | True |
| graph_snapshot_query | 2 | ordinary | 20/20 | 6,520 | 229.387 | True | True |
| graph_snapshot_query | 2 | serena | 20/20 | 6,619 | 220.706 | True | True |
| working_memory_batch | 1 | evidence | 22/22 | 8,563 | 254.081 | True | True |
| working_memory_batch | 1 | graphify | 22/22 | 7,871 | 251.554 | True | True |
| working_memory_batch | 1 | ordinary | 22/22 | 8,177 | 295.855 | True | True |
| working_memory_batch | 1 | serena | 22/22 | 9,080 | 307.778 | True | True |
| working_memory_batch | 2 | evidence | 22/22 | 9,242 | 273.355 | True | True |
| working_memory_batch | 2 | graphify | 22/22 | 6,586 | 208.034 | True | True |
| working_memory_batch | 2 | ordinary | 22/22 | 6,952 | 244.115 | True | True |
| working_memory_batch | 2 | serena | 22/22 | 7,563 | 265.663 | False | True |

## Paired differences

Treatment minus baseline. Each comparison has four pairs but only two distinct scenarios. Handoff differences charge the full draft + note + continuation pipeline.

| Treatment / baseline | Case | Repetition | Output-token delta | Seconds delta | Requirement-group delta |
| --- | --- | ---: | ---: | ---: | ---: |
| graphify / ordinary | graph_snapshot_query | 1 | -378 | 11.094 | 0 |
| graphify / ordinary | graph_snapshot_query | 2 | 69 | -17.631 | 0 |
| graphify / ordinary | working_memory_batch | 1 | -306 | -44.301 | 0 |
| graphify / ordinary | working_memory_batch | 2 | -366 | -36.081 | 0 |
| serena / ordinary | graph_snapshot_query | 1 | -201 | 60.592 | 0 |
| serena / ordinary | graph_snapshot_query | 2 | 99 | -8.681 | 0 |
| serena / ordinary | working_memory_batch | 1 | 903 | 11.922 | 0 |
| serena / ordinary | working_memory_batch | 2 | 611 | 21.549 | 0 |
| evidence / ordinary | graph_snapshot_query | 1 | 1,775 | 19.351 | 0 |
| evidence / ordinary | graph_snapshot_query | 2 | 1,157 | -0.724 | 0 |
| evidence / ordinary | working_memory_batch | 1 | 386 | -41.774 | 0 |
| evidence / ordinary | working_memory_batch | 2 | 2,290 | 29.240 | 0 |
| structured / generic | field_sync | 1 | 1,050 | 13.620 | 0 |
| structured / generic | field_sync | 2 | 1,136 | 30.550 | 0 |
| structured / generic | lease_workflows | 1 | -331 | -34.485 | 0 |
| structured / generic | lease_workflows | 2 | 1,816 | 24.256 | 0 |

## Ancillary and supplementary stages

| Stage | Recorded output tokens | Seconds | Complete capture | Integrity | Note delivered |
| --- | ---: | ---: | --- | --- | --- |
| draft__field_sync__r1__draft | 7,355 | 226.245 | True | True | not a note stage |
| draft__field_sync__r2__draft | 6,691 | 236.394 | True | True | not a note stage |
| draft__lease_workflows__r1__draft | 7,769 | 243.196 | True | True | not a note stage |
| draft__lease_workflows__r2__draft | 7,659 | 241.070 | True | True | not a note stage |
| note__field_sync__r101__note_generic | 1,220 | 75.134 | True | True | missing |
| note__field_sync__r1__note_structured | 1,401 | 75.709 | True | True | missing |
| note__field_sync__r2__note_generic | 1,542 | 61.799 | True | True | missing |
| note__field_sync__r2__note_structured | 1,641 | 67.576 | True | True | missing |
| note__lease_workflows__r102__note_generic | 1,122 | 54.703 | True | True | missing |
| note__lease_workflows__r1__note_generic | 1,334 | 59.792 | True | True | missing |
| note__lease_workflows__r1__note_structured | 1,521 | 74.493 | True | True | missing |
| note__lease_workflows__r2__note_structured | 1,657 | 72.254 | True | True | missing |
| navigation__graph_snapshot_query__r101__ordinary | 6,117 | 231.069 | False | True | not a note stage |
| navigation__graph_snapshot_query__r1__evidence | 8,173 | 218.394 | False | True | not a note stage |
| navigation__graph_snapshot_query__r1__ordinary | 7,742 | 236.343 | False | True | not a note stage |
| navigation__graph_snapshot_query__r2__evidence | 8,111 | 229.873 | False | True | not a note stage |
| note__field_sync__r1__note_generic | 1,049 | 69.401 | False | True | missing |
| note__lease_workflows__r2__note_generic | 1,179 | 72.284 | False | True | missing |
