"""Works in a real app the way the agent does: Notepad on Windows, TextEdit on macOS.

Runs in CI, where no person uses the screen. It opens the app, types into it and uses a menu.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from uap import app_control, computer_access, computer_apps  # noqa: E402

TEXT = "Báo giá tháng 1: 1.250.000 đ"


def number_of(screen: str, *wanted: str) -> int:
    for line in screen.splitlines():
        if line.startswith("[") and all(word in line for word in wanted):
            return int(line[1 : line.index("]")])
    raise SystemExit(f"no item with {wanted} in:\n{screen}")


def main() -> int:
    windows = sys.platform.startswith("win")
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if not app_control.backend.ready():
        print("SKIPPED: this machine does not let the test use the accessibility service")
        print([row["name"] for row in app_control.call(app_control.backend.running)])
        return 0
    folder = Path(tempfile.mkdtemp())
    note = folder / "ghi-chu.txt"
    note.write_text("", encoding="utf-8")
    subprocess.Popen(["notepad.exe", str(note)] if windows else ["open", "-a", "TextEdit", str(note)])
    name = "Notepad" if windows else "TextEdit"
    workspace = folder / "narna"
    computer_access.activate(workspace)
    computer_access.begin_request()
    row = None
    for _ in range(40):
        rows = app_control.call(app_control.backend.running)
        row = next((item for item in rows if name.lower() in (item["name"] + item["path"]).lower()), None)
        if row:
            break
        time.sleep(0.5)
    print("open apps:", [item["name"] for item in rows])
    if not row:
        raise SystemExit(f"{name} is not in the list of open apps")
    app = computer_apps.add_app(workspace, row["path"])["name"]

    def run(tool: str, **args: object) -> dict:
        began = time.monotonic()
        prepared = computer_access.prepare_change(workspace, tool, {"app": app, **args})
        if prepared.get("summary"):
            print(prepared["summary"])
        out = computer_access.run_tool(workspace, tool, prepared)
        print(f"--- {tool} {time.monotonic() - began:.1f}s\n{out.get('screen')}\n{ {k: v for k, v in out.items() if k != 'screen'} }")
        if not out["ok"]:
            raise SystemExit(f"{tool} failed")
        return out

    # Bringing TextEdit to the front before the note is open makes it add an empty "Untitled" window.
    for _ in range(40):
        seen = computer_access.run_tool(workspace, "computer_screen", {"app": app})
        if note.stem in str(seen.get("screen") or ""):
            break
        time.sleep(0.5)

    shown = run("computer_open_app")["screen"]
    editor = number_of(shown, "] document") if "] document" in shown else number_of(shown, "] field")
    shown = run("computer_act", steps=f"type {editor} = {TEXT}")["screen"]
    if TEXT not in shown:
        raise SystemExit("the typed text is not in the window")
    run("computer_act", steps="key ctrl+s\nwait 1")
    if TEXT not in note.read_text(encoding="utf-8-sig"):
        raise SystemExit(f"the file was not saved: {note.read_text(encoding='utf-8-sig')!r}")
    shown = run("computer_screen", find="File")["screen"]
    run("computer_act", steps=f"click {number_of(shown, '] menu', '\"File\"')}\nkey esc")
    print("APP CONTROL OK")
    return 0


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    os._exit(code)
