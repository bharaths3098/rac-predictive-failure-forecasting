# Literature matrix (working copy)

The entries below are taken from slide 22 of the RAC-1 presentation. The speaker notes commit to verifying each paper
against its original full text before RAC-2; until that is done the "What the study achieved" column is the slide's wording and the
**Verified** column stays empty. Do not cite from this table without checking the source.

| Topic | Paper (as on the slide) | Question studied | Reported achievement (slide wording) | Relevance to this study | Verified against full text |
|---|---|---|---|---|---|
| Rust | RustBelt — Jung et al., 2018 | Formal verification of ownership, borrowing and selected unsafe libraries | First machine-checked safety proof for a realistic subset of Rust | Grounds the memory-safety argument | |
| Rust | System Programming in Rust — Balasubramanian et al., 2017 | How ownership can improve systems software beyond basic memory safety | Zero-copy isolation, information-flow analysis, automatic checkpointing designs | Context for ownership-based service design | |
| Rust | Real-World Memory and Thread Safety — Qin et al., 2020 | How real projects use safe and unsafe Rust and where problems remain | Catalogue of common memory and concurrency problems, with guidance | Limits of the safety claim; relevant to the `unsafe`-free service code | |
| Rust | Runtime Performance of Rust — Zhang et al., 2022 | Equivalent Rust and C programs under controlled microbenchmarks | 1.77× average overhead in the selected tests, traced to checks and restrictions | Sets expectations: Rust is not automatically faster than C; the comparison here is against Python and Java | |
| Svelte | Modern Web Frameworks — Ollila et al., 2022 | Rendering strategies of Svelte, React, Angular, Vue and Blazor as complexity grows | Large scaling differences; compile-time optimisation and reactive models reduce rendering work | Motivates the dashboard choice; a front-end measurement is future work | |
| Svelte | Svelte and Angular Performance — Białecki and Pańczyk, 2021 | Matched Svelte 3 and Angular 10.2 apps adding and removing components | Svelte more efficient in the tested scenarios | As above | |

Evidence gap stated on the slide: prior work studies Rust and Svelte separately; this research tests them together in one predictive-maintenance platform.
