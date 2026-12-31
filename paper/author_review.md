# Items for author review before submission

This list is the record of what is verified, what is not, and what only the author can decide. The manuscript (`main.tex`) contains no placeholders; everything below is kept out of the text on purpose.

## 1. References

| Reference | Status |
|---|---|
| Jung et al. 2018 (RustBelt), Qin et al. 2020 (PLDI), Ollila et al. 2022 (J. Web Eng.) | authors, venue, year and DOI confirmed against the publishers' or authors' pages; claims in the text restricted to what those pages state |
| Balasubramanian et al. 2017 | authors, title, DOI confirmed; **pages and venue disagree between sources** (HotOS '17 proceedings 156-161 or SIGOPS Operating Systems Review 51(1) 94-99); pages left out of the entry; choose one |
| Zhang et al. 2022 | authors, title and ASE 2022 Industry Showcase confirmed; the conference page gives an **average overhead of about 1.75x**, slide 22 says **1.77x**; the text says "roughly 1.75 times"; read the full text and use its number; proceedings details (pages, DOI) not retrieved |
| Saxena et al. 2008 | taken from the readme of the NASA download (PHM08, Denver, October 2008); add page numbers or DOI from the proceedings |
| Chen and Guestrin 2016, Kingma and Ba 2015, Paszke et al. 2019, Abadi et al. 2016, Mann and Whitney 1947, Cliff 1993, Holm 1979 | entered from standard bibliographic details, **not re-checked online in this session**; verify in your reference manager |
| Burn | software citation (version 0.22.1, burn.dev); replace by a formal citation if the project provides one |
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

## 4. What would strengthen the paper before submission

1. Repeat the service and stack campaigns on a cloud instance with a fixed CPU frequency and ten runs per cell.
2. Run the stack comparison in a Chromium-based browser as well (heap and long tasks).
3. A load test between the capacity of Java and of Rust, with collector logging, to see whether the tail differences are garbage collection.
4. Repeat the systems benchmark with the C-MAPSS model; run FD002 and FD004; add a second real dataset (XJTU-SY or the cement data).
5. Persistence (Cassandra) and the MQTT path under the same protocol.

## 5. Reproducing the manuscript

`make paper` regenerates the tables and figures from `results/` and compiles `paper/main.pdf`. Every number in the tables comes from the result files; numbers in the prose were typed from those tables and are listed in section 3 of `docs/RESULTS.md`, `docs/STACKS.md` and `docs/ML_COMPARE.md` with their sources.
