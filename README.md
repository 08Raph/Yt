# YT Offline (web version)
A YouTube-style website that runs on **your PC** and opens in your browser - same features as the EXE.

- **Home**: your personal YouTube front page (sign in via Settings)
- **⬇ Download** on every video, **⬇⬇ Download Maximum** for the whole page, stopping at your GB limit
- **Library**: downloaded videos play offline in the browser (seeking works)
- Search, quality, folder and GB limit in Settings

## Start (Windows)
Install Python 3.10+ (tick "Add to PATH"), then double-click **run_web.bat** - the site opens at http://localhost:8080.

## Start (Mac/Linux)
    ./run_web.sh

## Use it from an iPad / phone
Run `python server.py --lan`, then open `http://<your-PC-IP>:8080` on the same Wi-Fi. Anyone on your network could use it while LAN mode is on.

## Sign in
Log in to YouTube in Firefox/Chrome/Edge on the PC, then pick that browser in Settings. If Chrome/Edge block cookie access, use Firefox or a cookies.txt file.

## Why not a static GitHub Pages site?
GitHub Pages can only host static files; browsers can't fetch YouTube videos directly (CORS) and can't run yt-dlp. So the downloading happens in `server.py` on your PC and the website is the interface. You can also run it anywhere with Docker (`docker build -t ytoffline . && docker run -p 8080:8080 ytoffline`).

Install [ffmpeg](https://ffmpeg.org) for qualities above ~720p.

## Desktop EXE
`desktop/` has the Tkinter version; the *Build EXE* GitHub Action builds `YTOffline.exe`.

## Note
Personal offline use only. Downloading may violate YouTube's Terms of Service and creators' copyright.
