# Items for author review before submission

This list is the record of what is verified, what is not, and what only the author can decide. The manuscript (`main.tex`) contains no placeholders; everything below is kept out of the text on purpose.

## 1. References

The bibliography has 45 entries. In the second revision every entry except the two noted below was checked against a publisher, proceedings, arXiv or index page (authors, title, venue, year, and pages or DOI where the entry gives them); fields that the sources did not confirm or that disagreed between sources were left out of the entry instead of guessed.

| Reference | Status |
|---|---|
| Jung 2018, Qin 2020, Ollila 2022, Lei 2018, Zonta 2020, Zheng 2017, Li 2018, Saxena 2008 (metrics), Dean and Barroso 2013, Pereira 2017 | checked in the first revision against publisher or index pages |
| Chen and Guestrin 2016, Kingma and Ba 2015, Abadi 2016, Mann and Whitney 1947 (DOI added), Cliff 1993 (DOI added), Holm 1979 (DOI added), Pedregosa 2011, Harris 2020 (DOI added), Virtanen 2020 (DOI added), Bostock 2011 (DOI added), Guo 2017, Paszke 2019 | confirmed online in the second revision. Paszke: the page range was not confirmed and is left out. Virtanen: some index records list a different first author; the Nature Methods paper is cited with Virtanen first, as in the repository and university copies |
| Schroeder 2006, Mytkowicz 2009, Kalibera and Jones 2013, Hoefler and Belli 2015, Barrett 2017, Maricq 2018, Zhang 2016 (Treadmill), Lion 2016, Crankshaw 2017, Nakandala 2020, Sculley 2015, Lee 2015, Lemire 2021 | new in the second revision; authors, venue, year and pages or DOI confirmed online. Crankshaw: the third author is spelled "Giulio" in the arXiv version and "Guilio" in the USENIX record; the entry uses "Giulio". Lion et al.: pages 383-400 as in the USENIX record |
| Georges 2007 | authors, venue and pages 57-76 confirmed; the DOI differs between sources (10.1145/1297027.1297033 and 10.1145/1297105.1297033), so the entry has no DOI |
| Clinger 1990 | cited as ACM SIGPLAN Notices 25(6), 92-101; the DOI differs between sources and is left out |
| Langdale and Lemire 2019 | journal, volume, issue and DOI confirmed; pages not confirmed, left out |
| Gan 2019 (DeathStarBench) | title, venue and DOI confirmed; pages not confirmed and the author list is abbreviated ("and others") |
| Olston 2017 (TensorFlow-Serving) | arXiv 1712.06139, authors confirmed; the sources disagree on whether it appeared at a NIPS 2017 workshop or the main conference, so it is cited as a preprint |
| Carvalho 2019 | journal, volume, article number and DOI confirmed; the middle names and the order of the authors vary between listings, so check them on the journal page |
| Balasubramanian et al. 2017 | authors, title, DOI confirmed; **pages and venue disagree between sources** (HotOS '17 proceedings 156-161 or SIGOPS Operating Systems Review 51(1) 94-99); pages left out of the entry; choose one |
| Zhang et al. 2022 | authors, title and ASE 2022 Industry Showcase confirmed; the conference page gives an **average overhead of about 1.75x**, slide 22 says **1.77x**; the text says "roughly 1.75 times"; read the full text and use its number; proceedings details (pages, DOI) not retrieved |
| Saxena et al. 2008 (damage propagation) | taken from the readme of the NASA download (PHM08, Denver, October 2008); add page numbers or DOI from the proceedings |
| Burn | software citation (version 0.22.1, github.com/tracel-ai/burn, accessed 1 January 2027); the year is "n.d."; check whether the project provides a formal citation (for example a CITATION file) and whether "Tracel AI" is the author form it requests |
| Białecki and Pańczyk 2021 (Svelte against Angular, slide 22) | **not found**, therefore not cited; verify before adding |

## 2. Decisions that belong to the author

* Target journal, template and word limit (the draft is a generic article; the journal's class file can re-typeset it).
* Author list and order (the draft lists one author; whether the supervisor is a co-author is your decision), affiliations, ORCID, funding, competing interests and ethics statement (no human participants or personal data are involved).
* **Disclosure of computational assistance.** Many publishers require a statement on the use of generative tools in writing or in producing software, while the writing rules in your instructions say to keep such mentions out of the manuscript. The draft follows your rule and contains no such statement. Check the target journal's policy before submission; the decision and the wording are yours.

## 3. Claims worth a second look

* "Roughly 1.75 times" overhead (Zhang et al.): see above.
* The Java memory figure includes the 256 MB initial heap that was configured; the manuscript says so.
* The lower Java tail at heavy load than at light load is attributed to JIT warm-up as a possibility, not as a finding.
* The explanation of the residual differences between learning frameworks (Adam epsilon placement, summation order) is stated as untested.
* The cause of the failure of linear and neural models on FD003 is stated as not diagnosed.

## 3b. Findings of the second revision, to check

* **Headline campaign.** Section 5.2 now reports `results/campaign_v2/` (correctly rounded number parsing, four services, balanced power profile, kernel 7.0.0-56, every run guarded, 0 of 220 runs touched by input). The first campaign (default parser) and the repeat (`results/campaign_exact/`) are reported as two further sessions in Section 5.5 (Table "three sessions"); ratios agree (Rust over Java 1.19, 1.29, 1.20; over Python 12.4, 14.2, 13.0).
* **Host variation is explained, not removed.** Pilot of 19 runs: capacity 31 216 to 86 159 requests/s, mean clock 1.18 to 2.39 GHz (Spearman 0.93), CPU cost per request 114 thousand cycles (CV 2 %). The pilot compared the balanced and performance power profiles; it was partly shared with other work (one run excluded, busy 0.8), so the statement that the performance profile did not help is weak and worded as a pilot result. The power profile was not changed for the headline campaign.
* **Python memory changed between sessions** (795 MB in the first two, 334 MB in the headline campaign, per process 200 against 84 MB and 4 against 2 threads) with the same code and package versions; the only difference found is the reboot into a newer kernel after an unattended upgrade. The paper says the cause is unidentified. If you want it resolved, rerun the untuned Python capacity test on the old kernel (`/boot` still has 7.0.0-44).
* **Clock differs between stages.** The governor runs the server's CPUs at different clocks at saturation and at the open-loop loads (1.1 to 3.6 GHz in the medians of the run files), so the burst peak is not exactly "150 % of capacity" at the clock of the burst runs; the text says only that the offered loads do not account for the clock.
* **Tuned Python** uses only packages already in the environment; the paper lists what was not tried (uvloop, orjson, compiled tree evaluators, ONNX runtime). A reviewer may ask for them.
* **Dense networks** reach test AUROC 0.977 (XGBoost 0.984); they were trained once (seed 11) with the recipe of the framework comparison and are there for their compute profile, not as a model recommendation.
* **Rust with dense networks** was faster relative to Java than with trees (1.42 against 1.20). The explanation (vectorisation by the JIT) is stated as untested.
* **Isolated stalls.** One Java run at 40 000 msg/s (p99 519 ms, longest GC pause 17.6 ms) and several Rust runs at 50 000 to 65 000 msg/s show stalls with no identified cause (first-campaign session with the default parser). The text says the cause is unknown.
* **Holm over seven load levels** cannot go below 0.056 with five runs, so the low-load Rust/Java tail differences in the overload experiment are described as consistent in direction but not significant. In the campaigns Holm is applied within three baselines (smallest attainable 0.024).
* **Dataset table values** (rows, windows, prevalence, median cycles per engine) were recomputed from the files in `data/`.
* **Dashboard and `docs/RESULTS_TABLES.md`** still show the first campaign; the README says so.

## 4. What would strengthen the paper before submission

1. Repeat the service campaign on a second machine or a cloud instance with a fixed CPU frequency and ten runs per cell (the largest remaining threat to validity).
2. Run the stack comparison in a Chromium-based browser as well (heap and long tasks).
3. (done) Overload ramp with collector logging, and the systems benchmark with the C-MAPSS model; see Section 5.5. Still open: FD002 and FD004 and a second real dataset (XJTU-SY or the cement data).
5. Persistence (Cassandra) and the MQTT path under the same protocol.

## 5. Reproducing the manuscript

`make paper` regenerates the tables and figures from `results/` and compiles `paper/main.pdf`. Every number in the tables comes from the result files; numbers in the prose were typed from those tables and are listed in section 3 of `docs/RESULTS.md`, `docs/STACKS.md` and `docs/ML_COMPARE.md` with their sources.
