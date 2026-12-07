# YT Offline
YouTube-style desktop app (Python/Tkinter + yt-dlp) to save videos for offline viewing.

- **Home**: your personal YouTube front page (sign in via Settings)
- **⬇ Download** on every video; **⬇⬇ Download Maximum** grabs the whole page, stopping at your GB limit
- **Library**: everything downloaded, plays offline with your default video player
- Search, quality selection, download folder in Settings

## Run
    pip install -r requirements.txt
    python ytoffline.py
Install [ffmpeg](https://ffmpeg.org) (on PATH) for qualities above ~720p.

## Sign in
Log in to YouTube in Firefox/Chrome/Edge, then pick that browser in Settings. If Chrome/Edge block cookie access, use Firefox or export a cookies.txt.

## EXE
Push to GitHub: the *Build EXE* Action produces `YTOffline.exe` under Actions → Artifacts. Or run `pyinstaller --onefile --windowed --name YTOffline --collect-all yt_dlp ytoffline.py`.

## Note
For personal offline use only. Downloading may violate YouTube's Terms of Service and creators' copyright - you are responsible for how you use it.
