# Decisions taken while the author was away

Working notes, not part of the manuscript. Each item can be reversed.

1. **Layout.** `elsarticle` is not installed on this machine, so the manuscript uses a generic Q1 review layout (title page, structured abstract, highlights, graphical abstract, keywords, line numbers, double spacing). Re-typesetting into the target journal's class is mechanical.
2. **Declarations.** Funding, competing interests, ethics, contributions and the author list are not known; they are listed in `submission/declarations_to_confirm.md` and not asserted in the manuscript.
3. **Generative-tool disclosure.** The manuscript contains no such statement, following the rule in the author's writing instructions. Many journals require one; see `author_review.md`.
4. **Dataset section** added, including the GitHub profile and repository as the source of the synthetic fleet, code and results, and NASA C-MAPSS as the real dataset with its checksum.
5. **Extra experiments** run on an idle machine while the author was asleep: cost of exact float parsing, the services with the C-MAPSS model, a Rust/Java overload ramp with GC logging. A contaminated first parse-cost reading (a second dashboard process was running) was archived in `results/archive/parse_cost_contaminated/` and rerun.
6. **References.** Only entries that were checked, or are standard, are cited; unverified items are marked in `author_review.md`. A reference that could not be found was not cited.
7. **Results kept as measured.** The new experiments include null and unfavourable results (Rust tail stalls near saturation, no significant low-load difference between Rust and Java), and they are reported as such.
