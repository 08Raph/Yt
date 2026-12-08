"""YT Offline (web version): YouTube-style site that runs on your PC and opens in the browser.
python server.py   ->  http://localhost:8080      (add --lan to open it from your iPad/phone on the same Wi-Fi)"""
import json, os, queue, shutil, sys, threading, urllib.request
from pathlib import Path
from flask import Flask, jsonify, request, send_file, send_from_directory, abort
import yt_dlp

APP = Path.home() / ".ytoffline"; THUMBS = APP / "thumbs"
CFG_F, LIB_F = APP / "config.json", APP / "library.json"
APP.mkdir(exist_ok=True); THUMBS.mkdir(exist_ok=True)
DEFAULT = {"folder": str(Path.home() / "Videos" / "YTOffline"), "limit_gb": 10.0,
           "quality": 720, "browser": "none", "cookiefile": ""}
app = Flask(__name__, static_folder="static")
lock = threading.Lock()
jobs = queue.Queue()
state = {"busy": False, "msg": "Ready", "progress": 0, "stop": False, "pending": 0, "tick": 0}


def load(p, d):
    try: return json.loads(p.read_text(encoding="utf-8"))
    except Exception: return d
def save(p, d): p.write_text(json.dumps(d, indent=2), encoding="utf-8")
def cfg(): return {**DEFAULT, **load(CFG_F, {})}
def lib(): return load(LIB_F, {})
def used(l=None): return sum(v.get("size", 0) for v in (l or lib()).values() if os.path.exists(v["path"]))
def auth():
    c = cfg(); o = {}
    if c["browser"] != "none": o["cookiesfrombrowser"] = (c["browser"],)
    elif c["cookiefile"]: o["cookiefile"] = c["cookiefile"]
    return o
def msg(m): state["msg"] = m


class Cancelled(Exception): pass


@app.get("/")
def index(): return send_from_directory("static", "index.html")


@app.get("/api/feed")
def feed():
    q = request.args.get("q", "").strip()
    url = f"ytsearch30:{q}" if q else "https://www.youtube.com/"
    opts = {"quiet": True, "extract_flat": True, "skip_download": True, "playlistend": 40, **auth()}
    try:
        with yt_dlp.YoutubeDL(opts) as y: info = y.extract_info(url, download=False)
        out = [{"id": e["id"], "title": e.get("title") or "", "duration": e.get("duration"),
                "channel": e.get("channel") or e.get("uploader") or ""}
               for e in (info.get("entries") or []) if e and e.get("id") and len(e["id"]) == 11]
        err = "" if out else ("Nothing found. For your personal Home feed, sign in via Settings." if not q else "No results.")
        return jsonify(items=out, error=err)
    except Exception as ex:
        return jsonify(items=[], error="Couldn't load this feed. For Home you must be signed in (Settings). " + str(ex)[:300])


@app.get("/api/library")
def library():
    l = lib(); items = [{"id": k, **v} for k, v in l.items() if os.path.exists(v["path"])]
    c = cfg()
    return jsonify(items=items, used_gb=round(used(l) / 1e9, 2), limit_gb=c["limit_gb"])


@app.delete("/api/library/<vid>")
def delete(vid):
    l = lib(); v = l.pop(vid, None)
    if v:
        try: os.remove(v["path"])
        except OSError: pass
        save(LIB_F, l)
    return jsonify(ok=True)


@app.get("/media/<vid>")
def media(vid):
    v = lib().get(vid)
    if not v or not os.path.exists(v["path"]): abort(404)
    return send_file(v["path"], conditional=True)   # range requests -> seeking works


@app.get("/thumb/<vid>")
def thumb(vid):
    p = THUMBS / f"{vid}.jpg"
    if not all(ch in "-_" or ch.isalnum() for ch in vid): abort(404)
    if not p.exists(): abort(404)
    return send_file(p)


@app.get("/api/settings")
def get_settings(): return jsonify({**cfg(), "ffmpeg": bool(shutil.which("ffmpeg"))})


@app.post("/api/settings")
def set_settings():
    d = request.get_json(force=True); c = cfg()
    try: c["limit_gb"] = float(d.get("limit_gb", c["limit_gb"]))
    except (TypeError, ValueError): return jsonify(error="Limit must be a number"), 400
    c["quality"] = int(d.get("quality", c["quality"])); c["browser"] = d.get("browser", c["browser"])
    c["cookiefile"] = d.get("cookiefile", c["cookiefile"]); c["folder"] = d.get("folder", c["folder"])
    os.makedirs(c["folder"], exist_ok=True); save(CFG_F, c)
    return jsonify(ok=True)


@app.post("/api/download")
def download():
    items = request.get_json(force=True).get("items", [])
    l = lib(); items = [v for v in items if v.get("id") and v["id"] not in l]
    if not items: return jsonify(error="Nothing new to download.")
    with lock: state["pending"] += len(items)
    state["stop"] = False
    for v in items: jobs.put(v)
    return jsonify(queued=len(items))


@app.post("/api/stop")
def stop():
    state["stop"] = True
    try:
        while True: jobs.get_nowait(); state["pending"] = max(0, state["pending"] - 1)
    except queue.Empty: pass
    return jsonify(ok=True)


@app.get("/api/status")
def status(): return jsonify(state)


def worker():
    while True:
        v = jobs.get(); state["busy"] = True; c = cfg(); limit = c["limit_gb"] * 1e9
        try:
            if state["stop"]: continue
            base = used()
            if base >= limit:
                msg(f"Limit of {c['limit_gb']} GB reached - stopped."); state["stop"] = True; continue
            h = int(c["quality"]); ff = shutil.which("ffmpeg")
            fmt = f"bv*[height<={h}]+ba/b[height<={h}]/b" if ff else f"b[ext=mp4][height<={h}]/b[ext=mp4]/b"
            def hook(d, base=base):
                if state["stop"]: raise Cancelled()
                if d["status"] == "downloading":
                    tot = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                    if tot and base + tot > limit * 1.02: raise Cancelled()
                    if tot: state["progress"] = round((d.get("downloaded_bytes") or 0) * 100 / tot)
            os.makedirs(c["folder"], exist_ok=True)
            opts = {"quiet": True, "noprogress": True, "format": fmt, "progress_hooks": [hook],
                    "outtmpl": os.path.join(c["folder"], "%(title).120B [%(id)s].%(ext)s"),
                    "windowsfilenames": True, **auth()}
            if ff: opts["merge_output_format"] = "mp4"
            msg(f"Downloading: {v.get('title','')[:70]}  ({state['pending']} left)")
            try:
                with yt_dlp.YoutubeDL(opts) as y:
                    info = y.extract_info(f"https://www.youtube.com/watch?v={v['id']}", download=True)
                    rd = info.get("requested_downloads") or []
                    path = rd[0]["filepath"] if rd else y.prepare_filename(info)
                l = lib()
                l[v["id"]] = {"title": v.get("title", ""), "channel": v.get("channel", ""),
                              "duration": v.get("duration"), "path": path, "size": os.path.getsize(path)}
                save(LIB_F, l)
                try:
                    urllib.request.urlretrieve(f"https://i.ytimg.com/vi/{v['id']}/mqdefault.jpg", THUMBS / f"{v['id']}.jpg")
                except Exception: pass
                state["tick"] += 1
            except Cancelled:
                msg("Stopped (cancelled or would exceed the GB limit).")
            except Exception as ex:
                msg(f"Skipped (error): {str(ex)[:90]}")
        finally:
            with lock: state["pending"] = max(0, state["pending"] - 1)
            if jobs.empty():
                state["busy"] = False; state["progress"] = 0
                if not state["stop"]: msg(f"Finished. Library {used()/1e9:.2f} GB")
            jobs.task_done()


if __name__ == "__main__":
    host = "0.0.0.0" if "--lan" in sys.argv else "127.0.0.1"
    threading.Thread(target=worker, daemon=True).start()
    print(f"\n  YT Offline running ->  http://localhost:8080   ({'LAN access ON - anyone on your Wi-Fi can use it' if host=='0.0.0.0' else 'this PC only'})\n")
    app.run(host=host, port=8080, threaded=True)
