"""Capture full-page screenshots of the dashboard tabs (headless Firefox) into docs/screenshots.

    # with the dashboard running, e.g. `bash scripts/arena.sh`
    python scripts/capture_screenshots.py --url http://127.0.0.1:8780 --wait 20

The Arena screenshot shows live readings, so give the stacks time (--wait) before it is taken."""
import argparse
import os
import time
from pathlib import Path

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.firefox.options import Options
from selenium.webdriver.firefox.service import Service

OUT = Path(__file__).resolve().parent.parent / "docs" / "screenshots"
SHOTS = [("01_live_fleet", "live", 4), ("02_stack_arena_live", "arena", None), ("03_stack_results", "stacks", 3), ("04_ml_frameworks", "ml", 3),
         ("05_service_benchmarks", "bench", 3), ("06_models_synthetic", "models", 3), ("07_models_cmapss", "models", 3), ("08_system_and_evidence", "arch", 3)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8780")
    ap.add_argument("--wait", type=float, default=20)
    ap.add_argument("--width", type=int, default=1500)
    ap.add_argument("--only", default="", help="comma-separated screenshot names to (re)capture")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    o = Options(); o.add_argument("-headless")
    d = webdriver.Firefox(options=o, service=Service("/snap/bin/geckodriver"))
    try:
        d.set_window_size(a.width, 1000)
        only = [x for x in a.only.split(",") if x]
        for name, tab, wait in SHOTS:
            if only and name not in only:
                continue
            d.get(f"{a.url}/?shot={name}#{tab}")
            time.sleep(1.5)
            d.execute_script("document.documentElement.dataset.theme='dark'")
            if name == "01_live_fleet":
                d.execute_script("document.querySelector('button.card')?.click()")  # cards re-render every second: click through JS
            if name.startswith("02"):
                # let the five embedded dashboards run in view (they report the live metrics), then photograph
                frames = d.find_element(By.CSS_SELECTOR, ".frames")
                d.execute_script("arguments[0].scrollIntoView({block:'center'})", frames)
                time.sleep(a.wait)
                hide = [b for b in d.find_elements(By.CSS_SELECTOR, "button.btn") if "dashboards" in b.text]
                if hide:
                    hide[0].click()  # lighter page for the full-page capture; readings already collected
                d.execute_script("window.scrollTo(0, 0)")
                time.sleep(1.5)
            if name == "07_models_cmapss":
                for b in d.find_elements(By.CSS_SELECTOR, ".seg button"):
                    if "C-MAPSS" in b.text:
                        b.click()
            time.sleep(1 if wait is None else wait)
            f = OUT / f"{name}.png"
            d.get_full_page_screenshot_as_file(str(f))
            print(name, f.stat().st_size // 1024, "KiB")
        # each stack's own dashboard (backend on its own port, frontend served by that backend)
        d.set_window_size(1300, 900)
        for fname, port, label in () if (only and not any(o.startswith(('09', '10', '11', '12', '13')) for o in only)) else (("09_stack_rust_svelte", 9101, "Rust + Svelte"), ("10_stack_python_react", 9102, "Python + React"), ("11_stack_python_angular", 9103, "Python + Angular"),
                                   ("12_stack_java_react", 9104, "Java + React"), ("13_stack_java_angular", 9105, "Java + Angular")):
            d.get(f"http://127.0.0.1:{port}/?shot={fname}")
            time.sleep(6)
            d.execute_script("document.querySelector('button.card')?.click()")
            time.sleep(3)
            f = OUT / f"{fname}.png"
            d.save_screenshot(str(f))
            print(fname, f.stat().st_size // 1024, "KiB")
    finally:
        d.quit()


if __name__ == "__main__":
    main()
