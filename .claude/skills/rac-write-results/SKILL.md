---
name: rac-write-results
description: Rules for writing results, README, slides and docs for the RAC project (research-integrity wording). Use when writing or editing any prose that reports measurements.
---

# Writing results for the RAC project

* Every number names its dataset (synthetic fleet or NASA C-MAPSS) and its source file; tables come from `bench/make_tables.py`, never typed by hand.
* Report negative or inconclusive outcomes (Rust vs Java latency tie, logistic regression on FD003) with the same prominence as wins; say what was not tested.
* Distinguish measured from inferred from proposed. Do not claim causes that were not diagnosed.
* No mention of AI tools or automated drafting in manuscript-style text; plain scholarly English, no stock phrases ("furthermore", "delve", "testament").
* Do not cite published numbers or papers that have not been checked against the source; mark them "to verify".
