# Sprint 8 - Evaluation and conclusion

**Goal:** measure the proposed method against baselines, understand the results and write the conclusion.

| Backlog item | ToDo | Status |
|--------------|------|--------|
| Reproducible experiment script (`scripts/run_experiments.py`): allocators x 4 scenarios, parking policies, cost weights, load, fleet size, latency; seeds, paired comparison | 12 | done |
| Results document with interpretation, limitations, future work ([08](../08-results.md)) | 12 | done |
| Final README (quick start, mapping of the 12 ToDo items to files) | 1, 12 | done |
| Example outputs (`examples/`) | 10 | done |

**Findings that changed the implementation**

* The first adaptive-parking policy was no better than staying put in the up-peak (it considered the lobby "covered" by one car). Reading the experiment, the cost model was extended by
  the queueing of simultaneous calls at one car; the policy now matches the best static policy in every regime (regression test added).
* The ablation `w_existing = 0` exposed starvation (average journey 1035 s), which justifies the term in the objective.

**Outcome:** 33-42 % lower average journey time than nearest-car, 20/20 paired wins; ESP32 code path verified identical to the reference.
