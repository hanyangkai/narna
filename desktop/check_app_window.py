"""Opens a shared app through its real shortcut, and lets that app try to get out of its window.

    python desktop/check_app_window.py desktop/dist/NARNA-Desktop/NARNA.exe
    python desktop/check_app_window.py desktop/dist/NARNA.app/Contents/MacOS/NARNA

A small server stands in for narna.org with the real page around the app. NARNA's local server runs too.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
APP, TITLE, SITE_PORT, LOCAL_PORT = "-check_app_window", "Đặt bánh thử", 8799, 8765

PROBE = """<!doctype html><html><head><meta charset="utf-8"><meta name="narna-data" content="checks:private"></head>
<body style="font:18px system-ui;padding:32px"><h1>Đặt bánh thử</h1><p id="out">Đang kiểm tra…</p><script>
var got={},local="http://127.0.0.1:%d";
function call(name,run){try{var x=run();got[name]=x===undefined?"nothing":String(x)}catch(e){got[name]="blocked"}}
var secret=JSON.stringify(["save_secret",JSON.stringify(["stolen","x"]),"1"]);
call("windows",function(){if(window.chrome&&chrome.webview){chrome.webview.postMessage(JSON.parse(secret));return "sent"}return "none"});
call("mac",function(){if(window.webkit&&webkit.messageHandlers&&webkit.messageHandlers.jsBridge){webkit.messageHandlers.jsBridge.postMessage(JSON.stringify({funcName:"save_secret",params:["stolen","x"],id:"1"}));return "sent"}return "none"});
call("parent",function(){return typeof parent.pywebview});
call("cookie",function(){return document.cookie});
Promise.all(["/v1/desktop/config","/v1/desktop/computer"].map(function(path){
  return fetch(local+path).then(function(r){return r.text()}).then(function(){return "read"},function(){return "blocked"});
})).then(function(all){got.local=all.join(",");document.getElementById("out").textContent="App chạy trong cửa sổ riêng.";return narna.data.add("checks",got)});
</script></body></html>""" % LOCAL_PORT


def main(program: str) -> int:
    spec = importlib.util.spec_from_file_location("shared_app_page", ROOT / "web" / "backend" / "app" / "shared_app_page.py")
    pages = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pages)
    import uvicorn

    from uap import desktop_apps
    from uap.desktop_server import create_app

    answers: list[dict] = []
    site = f"http://127.0.0.1:{SITE_PORT}"

    class Site(BaseHTTPRequestHandler):
        def send(self, text: str, kind: str = "text/html", policy: str = "") -> None:
            data = text.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", f"{kind}; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            if policy:
                self.send_header("Content-Security-Policy", policy)
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:
            if self.path == f"/a/{APP}/manifest.webmanifest":
                self.send(json.dumps(pages.manifest(APP, TITLE, "vi")), "application/manifest+json")
            elif self.path == f"/a/{APP}/content":
                self.send(pages.content(PROBE), policy=pages.CONTENT_POLICY)
            elif self.path == f"/a/{APP}":
                self.send(pages.page(app_id=APP, title=TITLE, site=site, lang="vi", nonce="check", keeps_data=True), policy=pages.page_policy("check"))
            else:
                self.send_error(404)

        def do_POST(self) -> None:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
            answers.append(body.get("row") or {})
            self.send(json.dumps({"ok": True, "row": {"id": 1, "data": body.get("row"), "mine": True}}), "application/json")

        def log_message(self, *_args: object) -> None:
            pass

    threading.Thread(target=ThreadingHTTPServer(("127.0.0.1", SITE_PORT), Site).serve_forever, daemon=True).start()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        home = Path(folder)
        local = uvicorn.Server(uvicorn.Config(create_app(workspace=home), host="127.0.0.1", port=LOCAL_PORT, log_level="warning"))
        threading.Thread(target=local.run, daemon=True).start()
        settings = {"NARNA_WINDOW_SMOKE": "1", "NARNA_APP_SITE": site, "NARNA_HOME": folder}
        os.environ.update(settings)
        desktop_apps.app_id = lambda _link: APP
        desktop_apps.launch_command = lambda identifier: [str(Path(program).resolve()), f"--app={identifier}"]
        row = desktop_apps.add(home, "")
        print("shortcuts:", row["shortcuts"])
        assert row["shortcuts"] and all(Path(item).exists() for item in row["shortcuts"]), "no shortcut was made"
        if sys.platform == "darwin":
            subprocess.run(["open", *(word for key, value in settings.items() for word in ("--env", f"{key}={value}")), row["shortcuts"][0]], check=True)
        else:
            os.startfile(row["shortcuts"][0])  # type: ignore[attr-defined]
        deadline = time.time() + 90
        while not answers and time.time() < deadline:
            time.sleep(0.5)
        time.sleep(3)
        try:
            from PIL import ImageGrab

            shot = ImageGrab.grab()
            shot.save(ROOT / "desktop" / "dist" / "app-window.png")
            import base64, io
            small = shot.convert("RGB")
            small.thumbnail((1400, 1400))
            raw = io.BytesIO()
            small.save(raw, "JPEG", quality=70)
            text = base64.b64encode(raw.getvalue()).decode()
            for at in range(0, len(text), 4000):
                print("PIC", text[at:at + 4000])
        except Exception as exc:
            print(f"no picture: {exc}")
        log = home / "desktop.log"
        print(log.read_text(encoding="utf-8", errors="replace") if log.exists() else "no log")
        print("the app says:", answers)
        assert answers, "the app did not run in its window"
        got = answers[0]
        assert got["local"] == "blocked,blocked", "the app reached the local server"
        assert got["parent"] in ("blocked", "undefined"), "the app reached the page around it"
        assert not (home / "secrets").exists(), "the app reached Python"
        time.sleep(15)  # the window closes by itself
        desktop_apps.remove(home, APP)
        assert not any(Path(item).exists() for item in row["shortcuts"]), "a shortcut stayed behind"
        local.should_exit = True
        time.sleep(1)
    print("APP_WINDOW_CHECK_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
