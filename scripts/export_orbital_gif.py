"""Record the existing orbital observatory as a GIF without rerunning physics.

Example (Playwright is an isolated export dependency):
    uv run --no-project --with playwright python scripts/export_orbital_gif.py
"""

import argparse
import json
import shutil
import subprocess
from pathlib import Path

CAPTURE_CSS = """
:root,html,body {
  color-scheme:light !important;
  --background:#ffffff !important;
  --foreground:#172a3a !important;
  --muted-foreground:#52616e !important;
  --border:#d5dde3 !important;
  --blue:#2178b8 !important;
  --green:#2e9868 !important;
  --red:#d53c35 !important;
  --viz-series-1:#158caa !important;
  --viz-series-2:#16805c !important;
  --viz-series-3:#b87510 !important;
  --font-size-base:16px !important;
  background:#ffffff !important;
}
#orbital-observatory-mainline {
  background:#ffffff !important;
  padding:20px 28px;
  box-sizing:border-box;
  gap:10px !important;
}
#orbital-observatory-mainline .ob-heading {padding-right:0}
#orbital-observatory-mainline canvas {height:500px !important}
#orbital-observatory-mainline .ob-timeline,
#orbital-observatory-mainline .viz-row,
#orbital-observatory-mainline .ob-controls {display:none !important}
#orbital-observatory-mainline .ob-note {gap:6px}
#orbital-observatory-mainline .ob-event-detail {gap:3px}
"""

CAPTURE_HOOK = """
  globalThis.__orbitalCapture={
    initialize(){ colors();resize(); },
    setFrame(y,seconds,scope){
      playing=false;
      year=Math.max(first,Math.min(last,y));
      yaw=-22+seconds*3;
      impactScope.value=scope;
      labels();render();
      return {year,scope,total:root.querySelector('#ob-total-catastrophic').textContent};
    },
    bounds:{first,last}
  };
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input",
        type=Path,
        default=Path("results/observatory/orbital-observatory-mainline.html"),
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("results/observatory/earth-collision-simulation-white.gif"),
    )
    parser.add_argument("--seconds", type=float, default=30)
    parser.add_argument("--fps", type=int, default=15)
    parser.add_argument("--width", type=int, default=900)
    parser.add_argument("--scope", choices=["all", "active"], default="all")
    parser.add_argument(
        "--browser",
        type=Path,
        default=Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
    )
    parser.add_argument("--preview", action="store_true")
    args = parser.parse_args()
    if args.seconds <= 0 or args.fps <= 0 or args.width < 500:
        parser.error("Duration/fps must be positive and width at least 500 pixels")
    if not shutil.which("ffmpeg"):
        parser.error("ffmpeg is required for GIF encoding")
    source = args.input.resolve()
    output = args.output.resolve()
    work = output.parent / "gif-capture" / output.stem
    work.mkdir(parents=True, exist_ok=True)
    fragment = source.read_text()
    # Add deterministic frame control only to this capture copy, never the app.
    end = fragment.rfind("})();")
    if end < 0:
        raise ValueError("The input is missing the orbital scene closure")
    fragment = fragment[:end] + CAPTURE_HOOK + fragment[end:]
    fragment += "\n<style>" + CAPTURE_CSS + "</style>\n"
    capture_source = work / "capture-fragment.html"
    capture_source.write_text(fragment)
    renderer = (
        Path.home()
        / ".codex/plugins/cache/openai-curated-remote/visualize/1.0.89/skills/visualize/scripts/render.py"
    )
    document = work / "capture.html"
    subprocess.run(
        ["python3", str(renderer), str(capture_source), str(document), "--force"],
        check=True,
        capture_output=True,
        text=True,
    )

    from playwright.sync_api import sync_playwright

    with sync_playwright() as engine:
        launch = {"headless": True}
        if args.browser.is_file():
            launch["executable_path"] = str(args.browser)
        browser = engine.chromium.launch(**launch)
        page = browser.new_page(
            viewport={"width": args.width + 32, "height": 1200},
            device_scale_factor=1,
            color_scheme="light",
        )
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(document.as_uri(), wait_until="load")
        page.wait_for_selector("iframe")
        frame = page.frames[1]
        frame.wait_for_function("typeof window.__orbitalCapture === 'object'")
        frame.evaluate("window.__orbitalCapture.initialize()")
        bounds = frame.evaluate("window.__orbitalCapture.bounds")
        root = frame.locator("#orbital-observatory-mainline")
        root.evaluate("(el,width)=>el.style.width=width+'px'", args.width)
        frame.evaluate("window.__orbitalCapture.initialize()")
        box = root.bounding_box()
        print(
            json.dumps({"bounds": bounds, "size": box, "scope": args.scope}), flush=True
        )
        count = 3 if args.preview else round(args.seconds * args.fps) + 1
        for index in range(count):
            fraction = index / (count - 1)
            y = bounds["first"] + fraction * (bounds["last"] - bounds["first"])
            status = frame.evaluate(
                "([y,t,scope])=>window.__orbitalCapture.setFrame(y,t,scope)",
                [y, fraction * args.seconds, args.scope],
            )
            prefix = "preview" if args.preview else "frame"
            root.screenshot(
                path=str(work / f"{prefix}-{index:05d}.png"), animations="disabled"
            )
            if index % max(1, args.fps * 3) == 0 or index == count - 1:
                print(
                    json.dumps({"frame": index + 1, "frames": count, **status}),
                    flush=True,
                )
        browser.close()
    if errors:
        raise RuntimeError("Capture page errors: " + "; ".join(errors))
    if args.preview:
        print("Preview images: " + str(work), flush=True)
        return
    print("Encoding GIF...", flush=True)
    # Dithering can turn even pure-white source pixels into tinted stippling.
    palette = "[0:v]split[a][b];[a]palettegen=reserve_transparent=0:stats_mode=diff[p];[b][p]paletteuse=dither=none:diff_mode=rectangle"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-framerate",
            str(args.fps),
            "-i",
            str(work / "frame-%05d.png"),
            "-filter_complex",
            palette,
            "-loop",
            "0",
            "-final_delay",
            "200",
            str(output),
        ],
        check=True,
    )
    metadata = {
        "source": str(source),
        "output": str(output),
        "scope": args.scope,
        "fps": args.fps,
        "motion_seconds": args.seconds,
        "frames": count,
        "background": "white",
        "size_bytes": output.stat().st_size,
        "last_frame": status,
    }
    output.with_suffix(".json").write_text(json.dumps(metadata, indent=2))
    print(json.dumps(metadata, indent=2), flush=True)


if __name__ == "__main__":
    main()
