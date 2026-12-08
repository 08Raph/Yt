"""YT Offline - YouTube-style desktop app to save videos for offline viewing.
Uses yt-dlp. Sign in by reusing the YouTube login of your browser (cookies)."""
import io, json, os, queue, shutil, subprocess, sys, threading, urllib.request
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

import yt_dlp
from PIL import Image, ImageTk

APP = Path.home() / ".ytoffline"
THUMBS = APP / "thumbs"
CFG_F, LIB_F = APP / "config.json", APP / "library.json"
APP.mkdir(exist_ok=True); THUMBS.mkdir(exist_ok=True)

BG, BAR, CARD, TXT, SUB, RED = "#0f0f0f", "#212121", "#181818", "#f1f1f1", "#aaaaaa", "#ff0000"
DEFAULT = {"folder": str(Path.home() / "Videos" / "YTOffline"), "limit_gb": 10.0,
           "quality": 720, "browser": "none", "cookiefile": ""}
BROWSERS = ["none", "firefox", "chrome", "edge", "brave", "opera", "chromium"]


def load(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def save(path, data):
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def fmt_dur(s):
    if not s: return ""
    s = int(s); h, r = divmod(s, 3600); m, sec = divmod(r, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"


class Cancelled(Exception):
    pass


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("YT Offline"); self.geometry("1280x800"); self.configure(bg=BG)
        self.cfg = {**DEFAULT, **load(CFG_F, {})}
        self.lib = load(LIB_F, {})          # id -> {title, channel, duration, path, size}
        self.q = queue.Queue(); self.imgs = {}; self.entries = []; self.view = "home"
        self.btns = {}; self.stop_all = False; self.busy = False
        self.dl_lock = threading.Lock()
        os.makedirs(self.cfg["folder"], exist_ok=True)
        self.build(); self.after(100, self.poll); self.show_home()

    # ---------- UI ----------
    def build(self):
        st = ttk.Style(self); st.theme_use("clam")
        st.configure("Horizontal.TProgressbar", troughcolor=BAR, background=RED, bordercolor=BAR)
        top = tk.Frame(self, bg=BAR, height=56); top.pack(fill="x")
        tk.Label(top, text="▶", fg=RED, bg=BAR, font=("Segoe UI", 22, "bold")).pack(side="left", padx=(16, 2))
        tk.Label(top, text="YT Offline", fg=TXT, bg=BAR, font=("Segoe UI", 16, "bold")).pack(side="left")
        self.search = tk.Entry(top, bg="#121212", fg=TXT, insertbackground=TXT, relief="flat",
                               font=("Segoe UI", 12), width=48)
        self.search.pack(side="left", padx=24, ipady=7); self.search.bind("<Return>", lambda e: self.do_search())
        self.mkbtn(top, "🔍", self.do_search, "#303030").pack(side="left")
        self.acct = self.mkbtn(top, "", self.settings, "#303030"); self.acct.pack(side="right", padx=12)
        self.mkbtn(top, "⬇⬇ Download Maximum", self.download_max, RED).pack(side="right", padx=4)
        self.mkbtn(top, "Library", self.show_library, "#303030").pack(side="right", padx=4)
        self.mkbtn(top, "Home", self.show_home, "#303030").pack(side="right", padx=4)
        self.refresh_acct()

        mid = tk.Frame(self, bg=BG); mid.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(mid, bg=BG, highlightthickness=0)
        sb = ttk.Scrollbar(mid, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y"); self.canvas.pack(side="left", fill="both", expand=True)
        self.grid_f = tk.Frame(self.canvas, bg=BG)
        self.win = self.canvas.create_window((0, 0), window=self.grid_f, anchor="nw")
        self.grid_f.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", self.on_resize)
        self.bind_all("<MouseWheel>", lambda e: self.canvas.yview_scroll(int(-e.delta / 120), "units"))

        bot = tk.Frame(self, bg=BAR, height=34); bot.pack(fill="x", side="bottom")
        self.status = tk.Label(bot, text="Ready", fg=TXT, bg=BAR, anchor="w", font=("Segoe UI", 10))
        self.status.pack(side="left", padx=12)
        self.bar = ttk.Progressbar(bot, length=260, maximum=100); self.bar.pack(side="right", padx=12, pady=6)
        self.stop_btn = self.mkbtn(bot, "Stop", self.stop, "#303030"); 

    def mkbtn(self, parent, text, cmd, color):
        return tk.Button(parent, text=text, command=cmd, bg=color, fg="white", relief="flat",
                         activebackground="#444", activeforeground="white", padx=12, pady=5,
                         font=("Segoe UI", 10, "bold"), cursor="hand2")

    def refresh_acct(self):
        c = self.cfg
        who = c["browser"] if c["browser"] != "none" else ("cookies.txt" if c["cookiefile"] else "")
        self.acct.config(text=f"👤 Signed in ({who})" if who else "👤 Sign in / Settings")

    def on_resize(self, e):
        self.canvas.itemconfig(self.win, width=e.width)
        cols = max(1, e.width // 300)
        if getattr(self, "cols", None) != cols and getattr(self, "shown", None) is not None:
            self.cols = cols; self.render(self.shown, self.view == "library")
        self.cols = cols

    def render(self, items, library=False):
        self.shown = items
        for w in self.grid_f.winfo_children(): w.destroy()
        self.btns = {}
        cols = getattr(self, "cols", 4)
        if not items:
            tk.Label(self.grid_f, text=self.empty_msg, fg=SUB, bg=BG, font=("Segoe UI", 13),
                     wraplength=700, justify="left").grid(padx=30, pady=40)
        for i, v in enumerate(items):
            f = tk.Frame(self.grid_f, bg=CARD, width=280); f.grid(row=i // cols, column=i % cols, padx=10, pady=10, sticky="n")
            img = tk.Label(f, bg="#222", width=40, height=9); img.pack()
            if v["id"] in self.imgs: img.config(image=self.imgs[v["id"]], width=0, height=0)
            else: threading.Thread(target=self.fetch_thumb, args=(v["id"], img), daemon=True).start()
            d = fmt_dur(v.get("duration"))
            tk.Label(f, text=v.get("title", ""), fg=TXT, bg=CARD, wraplength=270, justify="left",
                     font=("Segoe UI", 10, "bold"), anchor="w").pack(fill="x", padx=6, pady=(6, 0))
            tk.Label(f, text=f'{v.get("channel") or ""}   {d}', fg=SUB, bg=CARD, anchor="w",
                     font=("Segoe UI", 9)).pack(fill="x", padx=6)
            row = tk.Frame(f, bg=CARD); row.pack(fill="x", padx=6, pady=6)
            if v["id"] in self.lib and os.path.exists(self.lib[v["id"]]["path"]):
                self.mkbtn(row, "▶ Play offline", lambda x=v["id"]: self.play(x), "#2a7a2a").pack(side="left")
                if library: self.mkbtn(row, "🗑", lambda x=v["id"]: self.delete(x), "#303030").pack(side="left", padx=4)
            else:
                b = self.mkbtn(row, "⬇ Download", lambda x=v: self.download_one(x), RED); b.pack(side="left")
                self.btns[v["id"]] = b
        self.canvas.yview_moveto(0)

    def fetch_thumb(self, vid, label):
        p = THUMBS / f"{vid}.jpg"
        try:
            if not p.exists():
                data = urllib.request.urlopen(f"https://i.ytimg.com/vi/{vid}/mqdefault.jpg", timeout=10).read()
                p.write_bytes(data)
            im = Image.open(p).resize((280, 158))
            self.q.put(("thumb", vid, label, im))
        except Exception:
            pass

    def poll(self):
        try:
            while True:
                m = self.q.get_nowait()
                if m[0] == "thumb":
                    _, vid, label, im = m
                    self.imgs[vid] = ImageTk.PhotoImage(im)
                    try: label.config(image=self.imgs[vid], width=0, height=0)
                    except tk.TclError: pass
                elif m[0] == "status": self.status.config(text=m[1])
                elif m[0] == "progress": self.bar["value"] = m[1]
                elif m[0] == "feed": self.entries = m[1]; self.render(m[1], False)
                elif m[0] == "refresh": self.refresh_view()
                elif m[0] == "busy":
                    if m[1]: self.stop_btn.pack(side="right", padx=6)
                    else: self.stop_btn.pack_forget()
                elif m[0] == "error": messagebox.showerror("YT Offline", m[1])
        except queue.Empty:
            pass
        self.after(100, self.poll)

    def refresh_view(self):
        if self.view == "library": self.show_library()
        else: self.render(self.shown, False)

    # ---------- feeds ----------
    def auth_opts(self):
        o = {}
        if self.cfg["browser"] != "none": o["cookiesfrombrowser"] = (self.cfg["browser"],)
        elif self.cfg["cookiefile"]: o["cookiefile"] = self.cfg["cookiefile"]
        return o

    def load_feed(self, url, msg):
        self.q.put(("status", msg))
        def run():
            opts = {"quiet": True, "extract_flat": True, "skip_download": True, "playlistend": 40, **self.auth_opts()}
            try:
                with yt_dlp.YoutubeDL(opts) as y: info = y.extract_info(url, download=False)
                out = []
                for e in (info.get("entries") or []):
                    if e and e.get("id") and len(e["id"]) == 11:
                        out.append({"id": e["id"], "title": e.get("title") or "", "duration": e.get("duration"),
                                    "channel": e.get("channel") or e.get("uploader") or ""})
                if not out: self.empty_msg = "Nothing found. For your personal Home feed, open Settings and sign in."
                self.q.put(("feed", out)); self.q.put(("status", f"{len(out)} videos"))
            except Exception as ex:
                self.empty_msg = ("Couldn't load this feed.\nFor the Home feed you must be signed in "
                                  "(Settings → pick the browser where you're logged into YouTube).\n\n" + str(ex)[:300])
                self.q.put(("feed", [])); self.q.put(("status", "Feed failed"))
        threading.Thread(target=run, daemon=True).start()

    empty_msg = ""
    def show_home(self):
        self.view = "home"; self.shown = []; self.empty_msg = "Loading…"; self.render([])
        self.load_feed("https://www.youtube.com/", "Loading your front page…")

    def do_search(self):
        t = self.search.get().strip()
        if not t: return
        self.view = "search"; self.shown = []; self.empty_msg = "Searching…"; self.render([])
        self.load_feed(f"ytsearch30:{t}", f"Searching “{t}”…")

    def show_library(self):
        self.view = "library"
        items = [{"id": k, **v} for k, v in self.lib.items() if os.path.exists(v["path"])]
        self.empty_msg = "Nothing downloaded yet. Downloaded videos appear here and play offline."
        self.render(items, True)
        used = self.used_bytes() / 1e9
        self.status.config(text=f"Library: {len(items)} videos, {used:.2f} GB of {self.cfg['limit_gb']} GB limit")

    def play(self, vid):
        p = self.lib[vid]["path"]
        if sys.platform.startswith("win"): os.startfile(p)
        elif sys.platform == "darwin": subprocess.Popen(["open", p])
        else: subprocess.Popen(["xdg-open", p])

    def delete(self, vid):
        if messagebox.askyesno("Delete", "Delete this downloaded video from disk?"):
            try: os.remove(self.lib[vid]["path"])
            except OSError: pass
            self.lib.pop(vid, None); save(LIB_F, self.lib); self.show_library()

    # ---------- downloading ----------
    def used_bytes(self):
        return sum(v.get("size", 0) for v in self.lib.values() if os.path.exists(v["path"]))

    def fmt(self):
        h = int(self.cfg["quality"])
        if shutil.which("ffmpeg"):
            return f"bv*[height<={h}]+ba/b[height<={h}]/b", "mp4"
        return f"b[ext=mp4][height<={h}]/b[ext=mp4]/b", None

    def download_one(self, v):
        self.start_worker([v])

    def download_max(self):
        items = [v for v in self.shown if v["id"] not in self.lib]
        if self.view == "library" or not items:
            messagebox.showinfo("Download Maximum", "Open Home (or a search) first - it downloads every video shown on the page."); return
        gb = self.cfg["limit_gb"]
        if messagebox.askyesno("Download Maximum", f"Download up to {len(items)} videos from this page?\n"
                               f"It stops when your library reaches {gb} GB (change in Settings)."):
            self.start_worker(items)

    def stop(self):
        self.stop_all = True

    def start_worker(self, items):
        if self.busy:
            messagebox.showinfo("Busy", "A download is already running."); return
        self.busy = True; self.stop_all = False; self.q.put(("busy", True))
        threading.Thread(target=self.worker, args=(items,), daemon=True).start()

    def worker(self, items):
        limit = self.cfg["limit_gb"] * 1e9
        fmt, merge = self.fmt()
        done = 0
        try:
            os.makedirs(self.cfg["folder"], exist_ok=True)
            for n, v in enumerate(items, 1):
                if self.stop_all: break
                base = self.used_bytes()
                if base >= limit:
                    self.q.put(("status", f"Limit of {self.cfg['limit_gb']} GB reached - stopped.")); break
                def hook(d, base=base):
                    if self.stop_all: raise Cancelled()
                    if d["status"] == "downloading":
                        tot = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                        got = d.get("downloaded_bytes") or 0
                        if tot and base + tot > limit * 1.02: raise Cancelled()
                        if tot: self.q.put(("progress", got * 100 / tot))
                opts = {"quiet": True, "noprogress": True, "format": fmt, "progress_hooks": [hook],
                        "outtmpl": os.path.join(self.cfg["folder"], "%(title).120B [%(id)s].%(ext)s"),
                        "restrictfilenames": False, "windowsfilenames": True, **self.auth_opts()}
                if merge: opts["merge_output_format"] = merge
                self.q.put(("status", f"({n}/{len(items)}) Downloading: {v['title'][:70]}"))
                try:
                    with yt_dlp.YoutubeDL(opts) as y:
                        info = y.extract_info(f"https://www.youtube.com/watch?v={v['id']}", download=True)
                        rd = info.get("requested_downloads") or []
                        path = rd[0]["filepath"] if rd else y.prepare_filename(info)
                    self.lib[v["id"]] = {"title": v["title"], "channel": v.get("channel", ""),
                                         "duration": v.get("duration"), "path": path,
                                         "size": os.path.getsize(path)}
                    save(LIB_F, self.lib); done += 1
                    self.q.put(("refresh",))
                except Cancelled:
                    self.q.put(("status", "Stopped (cancelled or would exceed GB limit).")); 
                    if not self.stop_all: continue
                    break
                except Exception as ex:
                    self.q.put(("status", f"Skipped (error): {str(ex)[:80]}"))
            else:
                pass
            if not self.stop_all: self.q.put(("status", f"Finished - {done} downloaded. Library {self.used_bytes()/1e9:.2f} GB"))
        finally:
            self.busy = False; self.q.put(("progress", 0)); self.q.put(("busy", False)); self.q.put(("refresh",))

    # ---------- settings ----------
    def settings(self):
        w = tk.Toplevel(self, bg=BG); w.title("Settings / Sign in"); w.geometry("520x430"); w.grab_set()
        def lab(t): tk.Label(w, text=t, fg=TXT, bg=BG, anchor="w", font=("Segoe UI", 10, "bold")).pack(fill="x", padx=20, pady=(14, 2))
        lab("Sign in: use the YouTube login of this browser (log in to YouTube there first)")
        br = tk.StringVar(value=self.cfg["browser"]); ttk.Combobox(w, textvariable=br, values=BROWSERS, state="readonly").pack(fill="x", padx=20)
        lab("…or a cookies.txt file (if your browser blocks cookie access)")
        cf = tk.StringVar(value=self.cfg["cookiefile"]); r = tk.Frame(w, bg=BG); r.pack(fill="x", padx=20)
        tk.Entry(r, textvariable=cf).pack(side="left", fill="x", expand=True)
        tk.Button(r, text="…", command=lambda: cf.set(filedialog.askopenfilename() or cf.get())).pack(side="left")
        lab("Download folder")
        fo = tk.StringVar(value=self.cfg["folder"]); r = tk.Frame(w, bg=BG); r.pack(fill="x", padx=20)
        tk.Entry(r, textvariable=fo).pack(side="left", fill="x", expand=True)
        tk.Button(r, text="…", command=lambda: fo.set(filedialog.askdirectory() or fo.get())).pack(side="left")
        lab("Download Maximum limit (GB total for the library)")
        lim = tk.StringVar(value=str(self.cfg["limit_gb"])); tk.Entry(w, textvariable=lim).pack(fill="x", padx=20)
        lab("Max quality")
        ql = tk.StringVar(value=str(self.cfg["quality"])); ttk.Combobox(w, textvariable=ql, values=["360", "480", "720", "1080", "1440", "2160"], state="readonly").pack(fill="x", padx=20)
        def ok():
            try: g = float(lim.get().replace(",", "."))
            except ValueError: messagebox.showerror("Settings", "Limit must be a number"); return
            self.cfg.update(browser=br.get(), cookiefile=cf.get(), folder=fo.get(), limit_gb=g, quality=int(ql.get()))
            save(CFG_F, self.cfg); self.refresh_acct(); w.destroy(); self.show_home()
        tk.Button(w, text="Save", command=ok, bg=RED, fg="white", relief="flat", padx=20, pady=6).pack(pady=18)
        if not shutil.which("ffmpeg"):
            tk.Label(w, text="Tip: install ffmpeg for best quality (otherwise max ~720p).", fg=SUB, bg=BG).pack()


if __name__ == "__main__":
    App().mainloop()
