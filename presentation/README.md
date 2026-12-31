# Presentation kit

Everything needed to present the project, organised in the order of the talk.

| Item | Purpose |
|---|---|
| `SLIDE_OUTLINE.md` | 18-slide outline with figure, message and evidence file for every slide |
| `QA.md` | questions to expect and the supported answers |
| `figures/` | numbered figures (PNG, 150 dpi) and the architecture diagram (SVG); sorted in presentation order |
| `tables/` | headline benchmark table and model table as Markdown and CSV |
| `../docs/DEMO_SCRIPT.md` | step-by-step live demo and fallbacks |

Regenerate after any new analysis: `python scripts/build_presentation.py`.

Live demo: `make demo` (service, broker, simulator, console on http://127.0.0.1:8080). Without the service, the console plays a recorded replay
(open `dashboard/dist/index.html` through any static server, or use the GitHub Pages site once deployed).

The original RAC-1 deck is not part of this repository. Paste the figures into your own template (Alliance University layout and logo).
