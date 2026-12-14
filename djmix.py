#!/usr/bin/env python3
"""djmix: make a timestamped track list from a long DJ mix.

  python djmix.py check                  test that everything is installed
  python djmix.py setup                  choose how your pages play (saved)
  python djmix.py scan  mix.mp3          listen to the mix (slow, safe to stop)
                                        (a direct https:// link to audio also works)
  python djmix.py list  mix.mp3          write mix.tracks.txt for you to correct
  python djmix.py at    mix.mp3 11:01    re-check one moment
  python djmix.py html  mix.mp3 --youtube LINK
                                        make mix.html, a clickable page

Run "python djmix.py COMMAND -h" for options.
"""
import argparse
import asyncio
import html
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.error import URLError
from urllib.parse import parse_qs, quote, quote_plus, unquote, urlsplit
from urllib.request import Request, urlopen

SAMPLE = 12        # seconds of audio sent for each lookup
TIMEOUT = 15       # give up on one lookup after this many seconds
PAUSE = 4          # wait between lookups
BACKOFF = 45       # wait after a timeout or error
SAME_PLAY = 150    # hits of one track this close together are one play


# The recognition library prints harmless "unclosed session" notes. Hide them.
for name in ("asyncio", "aiohttp", "aiohttp_retry"):
    logging.getLogger(name).setLevel(logging.CRITICAL + 1)


def die(msg):
    sys.exit("Error: " + msg)


def clock(seconds):
    s = int(seconds)
    h, m, s = s // 3600, s % 3600 // 60, s % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def seconds(text, where=""):
    """Read 90, 1:30 or 1:02:03."""
    total = 0
    try:
        for part in str(text).split(":"):
            total = total * 60 + int(part)
    except ValueError:
        die(f"{where}'{text}' is not a time. Use 90, 1:30 or 1:02:03.")
    return total


def beside(mix, ending):
    return os.path.splitext(mix)[0] + ending


def need(mix=None):
    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            die(f"{tool} is not installed. See 'Install' in README.md.")
    if mix is not None and not os.path.isfile(mix):
        die(f"cannot find the file '{mix}'.")


def is_url(mix):
    return mix.lower().startswith(("http://", "https://"))


def url_name(url):
    """A safe local file name for the audio at this web address."""
    name = unquote(urlsplit(url).path).rsplit("/", 1)[-1]
    name = re.sub(r"[^\w .()-]", "_", name).strip(" .")
    if not name:
        return "mix.mp3"
    return name if os.path.splitext(name)[1] else name + ".mp3"


def fetch(url):
    """Download the audio at a direct link once, into this folder."""
    host = (urlsplit(url).hostname or "").lower()
    if host == "youtu.be" or host.endswith(("youtube.com", "youtube-nocookie.com")):
        die("this tool does not download from YouTube. Give it your audio file or a "
            "direct link to it, and pass the video with html --youtube LINK.")
    name = url_name(url)
    if os.path.isfile(name):
        print(f"Using the copy already downloaded: {name}")
        return name
    print(f"Downloading to {name} ...")
    part = name + ".part"
    try:
        request = Request(url, headers={"User-Agent": "djmix-tracklist"})
        with urlopen(request, timeout=60) as reply:
            if reply.headers.get_content_type() == "text/html":
                die("that link is a web page, not an audio file. Use a direct link to the audio.")
            with open(part, "wb") as f:
                shutil.copyfileobj(reply, f)
            size = reply.headers.get("Content-Length")
        if size and os.path.getsize(part) != int(size):
            die("the download stopped early. Run the command again.")
        os.replace(part, name)
    except (URLError, OSError, ValueError) as e:
        die(f"could not download the audio: {e}")
    finally:
        if os.path.exists(part):
            os.remove(part)
    return name


def path_arg(path):
    """Stop ffmpeg reading a name like 'Live:set.wav' as a web protocol."""
    return "file:" + path


def duration(mix):
    try:
        out = subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "csv=p=0", path_arg(mix)])
        return float(out)
    except (subprocess.CalledProcessError, ValueError):
        die(f"'{mix}' does not look like an audio file.")


async def lookup(mix, t, folder):
    """Identify the sample at t. Returns a record; 'err' means try again."""
    try:
        from aiohttp_retry import ExponentialRetry
        from shazamio import HTTPClient, Shazam
    except ImportError:
        die("shazamio is not installed. Run: pip install -r requirements.txt")
    snip = os.path.join(folder, "snip.wav")
    cut = subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-ss", str(t), "-t", str(SAMPLE),
         "-i", path_arg(mix), "-vn", "-ac", "1", "-ar", "44100", snip])
    if cut.returncode:
        die(f"ffmpeg could not read the mix at {clock(t)}. The file may be damaged.")
    try:
        # A new client each time: a client that has hung once tends to stay hung.
        # One attempt only: the library's own retries would hammer a busy service.
        client = Shazam(http_client=HTTPClient(
            retry_options=ExponentialRetry(attempts=1)))
        reply = await asyncio.wait_for(client.recognize(snip), TIMEOUT)
    except Exception as e:  # network, rate limit or timeout
        return {"t": t, "err": type(e).__name__}
    track = (reply or {}).get("track")
    if not track:
        if not isinstance(reply, dict) or "matches" not in reply:
            return {"t": t, "err": "request refused"}  # not the same as no match
        return {"t": t}
    return {"t": t, "artist": track.get("subtitle", "Unknown artist"),
            "title": track.get("title", "Unknown title")}


def load(path):
    """Read saved results. A later line for the same time replaces an earlier one."""
    rows = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            for line in f:
                try:
                    row = json.loads(line)
                    rows[row["t"]] = row
                except (ValueError, KeyError):
                    continue  # half-written line from a stopped run
    return rows


async def scan(args):
    need(args.mix)
    end = int(duration(args.mix))
    if args.end:
        end = min(end, seconds(args.end))
    start = seconds(args.start)
    if args.step < 5:
        die("--step must be 5 or more.")
    if start >= end:
        die(f"--start must be before {clock(end)}.")
    times = list(range(start, max(start, end - SAMPLE) + 1, args.step))
    hits = beside(args.mix, ".hits.jsonl")
    mark = {"size": os.path.getsize(args.mix), "length": int(duration(args.mix))}
    saved = None
    if os.path.exists(hits):
        with open(hits, encoding="utf-8") as f:
            saved = next((json.loads(l)["mix"] for l in f
                          if l.startswith('{"mix"')), None)
        if saved != mark:
            die(f"{hits} belongs to a different version of this audio. "
                "Rename or delete it, and the .tracks.txt file, then scan again.")
    done = load(hits)
    todo = [t for t in times if t not in done or "err" in done[t]]
    print(f"{len(times)} samples, {len(todo)} still to check.")
    if todo:
        print(f"Allow about {len(todo) * 10 // 60 + 1} min. You can stop with "
              "Ctrl+C and run the same command to continue.")
    failed_in_a_row = 0
    with tempfile.TemporaryDirectory() as folder, open(hits, "a", encoding="utf-8") as out:
        if saved is None:
            out.write(json.dumps({"mix": mark}) + "\n")
        out.write("\n")  # in case the last run stopped in the middle of a line
        for n, t in enumerate(todo, 1):
            rec = await lookup(args.mix, t, folder)
            out.write(json.dumps(rec) + "\n")
            out.flush()
            if "err" in rec:
                failed_in_a_row += 1
                print(f"[{n}/{len(todo)}] {clock(t)}  failed ({rec['err']}), waiting")
                if failed_in_a_row >= 8:
                    die("8 failures in a row. The service is probably limiting you. "
                        "Wait an hour, then run the same command again.")
                await asyncio.sleep(BACKOFF)
            else:
                failed_in_a_row = 0
                found = f"{rec['artist']} - {rec['title']}" if "title" in rec else "no match"
                print(f"[{n}/{len(todo)}] {clock(t)}  {found}")
                await asyncio.sleep(PAUSE)
    left = sum(1 for r in load(hits).values() if "err" in r)
    if left:
        print(f"{left} samples failed. Run the same command again to retry them.")
    print(f"Saved {hits}. Next: python djmix.py list {quote_arg(args.mix)}")


def quote_arg(path):
    return f'"{path}"' if " " in path else path


def norm(artist, title):
    title = re.sub(r"\s*[(\[](original( mix)?|mixed)[)\]]", "", title, flags=re.I)
    return (artist.strip().lower(), title.strip().lower())


def plays(rows):
    """Group hits of the same track, even when a blend interrupts them."""
    found, open_play = [], {}
    for r in sorted(rows, key=lambda r: r["t"]):
        if "title" not in r:
            continue
        key = norm(r["artist"], r["title"])
        play = open_play.get(key)
        if play and r["t"] - play["last"] <= SAME_PLAY:
            play["last"] = r["t"]
            play["hits"] += 1
        else:
            play = {"start": r["t"], "last": r["t"], "hits": 1,
                    "artist": r["artist"], "title": r["title"]}
            open_play[key] = play
            found.append(play)
    return found


def confirmed(play):
    """Heard in samples far enough apart that they share no audio."""
    return play["last"] - play["start"] >= 25


def make_list(args):
    hits = beside(args.mix, ".hits.jsonl")
    rows = load(hits)
    if not rows:
        die(f"no results yet. Run: python djmix.py scan {quote_arg(args.mix)}")
    out = beside(args.mix, ".tracks.txt")
    if os.path.exists(out):
        out = beside(args.mix, ".tracks.new.txt")
        print("Your edited list is left alone. Copy what you want from the new one.")
    found = plays(rows.values())
    failed = sorted(t for t, r in rows.items() if "err" in r)
    lines = [
        "# Track list. One track per line:  time | artist | title",
        "# Lines that start with ? were heard only once. Listen, then either",
        "# delete the ? to keep the track, or delete the line.",
        "# Lines that start with # are ignored. Add or edit lines freely.",
    ]
    if failed:
        lines.append(f"# NOT CHECKED ({len(failed)} samples failed): "
                     + ", ".join(clock(t) for t in failed[:20])
                     + (" ..." if len(failed) > 20 else ""))
    lines.append("")
    for p in found:
        mark = "" if confirmed(p) else "? "
        artist, title = (x.replace("|", "/") for x in (p["artist"], p["title"]))
        lines.append(f"{mark}{clock(p['start'])} | {artist} | {title}")
    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    sure = sum(confirmed(p) for p in found)
    print(f"Saved {out}: {sure} tracks heard twice or more, "
          f"{len(found) - sure} heard once (marked ?).")
    if not found:
        print("Nothing was recognised. Unreleased or edited music often is not. "
              "You can add lines to the file by hand.")
    if failed:
        print(f"Warning: {len(failed)} samples were never checked. Run scan again.")


async def at(args):
    need(args.mix)
    moment = seconds(args.time)
    last = max(0, int(duration(args.mix)) - SAMPLE)
    times = sorted({min(last, max(0, moment + d)) for d in (-24, -12, -4, 4, 16)})
    print(f"Checking around {clock(moment)}. Each line is a {SAMPLE} second sample.")
    with tempfile.TemporaryDirectory() as folder:
        for t in times:
            rec = await lookup(args.mix, t, folder)
            if "err" in rec:
                found = f"failed ({rec['err']}), run again in a minute"
            elif "title" in rec:
                found = f"{rec['artist']} - {rec['title']}"
            else:
                found = "no match"
            print(f"{clock(t)}  {found}", flush=True)
            await asyncio.sleep(BACKOFF if "err" in rec else PAUSE)
    print("During a blend two tracks can both be right. Trust your ears.")


def read_tracks(path):
    tracks, unsure = [], []
    with open(path, encoding="utf-8-sig") as f:
        for number, line in enumerate(f, 1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            once = line.startswith("?")
            parts = [p.strip() for p in line.lstrip("? ").split("|")]
            if len(parts) != 3:
                die(f"{path} line {number} should look like:  12:30 | Artist | Title")
            (unsure if once else tracks).append(
                (seconds(parts[0], f"{path} line {number}: "), parts[1], parts[2]))
    return sorted(tracks), sorted(unsure)


def link(text, query):
    url = "https://www.youtube.com/results?search_query=" + quote_plus(query)
    return (f'<a href="{html.escape(url)}" target="_blank" rel="noopener">'
            f"{html.escape(text)}</a>")


def items(tracks):
    return "\n".join(
        f'<li><button type="button" data-t="{t}">{clock(t)}</button> '
        f"{link(artist, artist)} : {link(title, artist + ' ' + title)}</li>"
        for t, artist, title in tracks)


AUDIO_PLAYER = '<audio controls preload="metadata" src="{src}"></audio>'

AUDIO_SCRIPT = """<script>
const player = document.querySelector("audio");
document.querySelectorAll("button[data-t]").forEach(b => b.onclick = () => {
  player.currentTime = Number(b.dataset.t);
  player.play();
});
</script>"""

YOUTUBE_PLAYER = """<div id="video"><div id="yt"></div></div>
<p id="msg" hidden>YouTube is not available right now.{fallback}</p>
<p>{buttons}<a id="open" href="https://www.youtube.com/watch?v={id}" target="_blank" rel="noopener">Open in YouTube</a></p>
<p><small>{note}</small></p>
{audio}"""

YOUTUBE_SCRIPT = """<script>
const id = "VIDEO_ID";
const video = document.querySelector("#video"), msg = document.querySelector("#msg");
const off = document.querySelector("#off"), link = document.querySelector("#open");
const audio = document.querySelector("audio");
let yt = null, ready = false, dead = false, copy = false, wanted = null;
const ytTime = () => ready && !dead ? yt.getCurrentTime() || 0 : 0;
function useCopy(t, start) {
  copy = true;
  video.hidden = true;
  audio.hidden = false;
  off.textContent = "Back to YouTube";
  if (ready && !dead) yt.pauseVideo();
  if (t) audio.currentTime = t;
  if (start) audio.play().catch(() => {});
}
function useYouTube() {
  const t = audio.currentTime;
  audio.pause();
  copy = false;
  audio.hidden = true;
  video.hidden = false;
  off.textContent = "Play with screen off";
  yt.seekTo(t, true);
  yt.playVideo();
}
function fail() {
  if (dead) return;
  dead = true;
  clearTimeout(timer);
  msg.hidden = false;
  video.hidden = true;
  if (!audio) return;
  off.hidden = true;
  if (!copy) useCopy(wanted, false);
}
if (off) off.onclick = () => {
  if (!copy) useCopy(ytTime(), true);
  else if (ready) useYouTube();
};
link.onclick = () => {
  const t = Math.floor(copy ? audio.currentTime : ytTime());
  link.href = "https://www.youtube.com/watch?v=" + id + (t ? "&t=" + t + "s" : "");
  if (audio) audio.pause();
  if (ready && !dead) yt.pauseVideo();
};
document.querySelectorAll("button[data-t]").forEach(b => b.onclick = () => {
  const t = Number(b.dataset.t);
  if (copy) {
    audio.currentTime = t;
    audio.play().catch(() => {});
  } else if (ready && !dead) {
    yt.seekTo(t, true);
    yt.playVideo();
  } else {
    wanted = t;
  }
});
window.onYouTubeIframeAPIReady = () => {
  yt = new YT.Player("yt", {
    videoId: id,
    host: "https://www.youtube-nocookie.com",
    playerVars: { rel: 0, playsinline: 1 },
    events: {
      onReady: () => {
        ready = true;
        clearTimeout(timer);
        if (wanted !== null && !copy) { yt.seekTo(wanted, true); yt.playVideo(); }
      },
      onError: fail
    }
  });
};
const api = document.createElement("script");
api.src = "https://www.youtube.com/iframe_api";
api.onerror = fail;
const timer = setTimeout(() => { if (!ready) fail(); }, 10000);
document.head.appendChild(api);
</script>"""

PLAY_MODES = {
    "youtube": "YouTube only. The video owner gets the plays. No copy is hosted.",
    "backup": "YouTube first, with your copy of the audio as a backup if YouTube is "
              "unavailable, and a button to keep playing with the screen off. Only "
              "if you have the right to publish the audio.",
    "audio": "Your own audio file only. Only if you have the right to publish it.",
}
SETTINGS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "djmix.json")


def saved_play():
    try:
        with open(SETTINGS, encoding="utf-8") as f:
            mode = json.load(f).get("play")
    except (OSError, ValueError, AttributeError):
        return None
    return mode if mode in PLAY_MODES else None


def ask_play():
    """Ask how new pages should play, and remember the answer."""
    modes = list(PLAY_MODES)
    print("How should your pages play a mix?")
    for n, mode in enumerate(modes, 1):
        print(f"  {n}. {PLAY_MODES[mode]}")
    while True:
        answer = input("Type 1, 2 or 3: ").strip()
        if answer in ("1", "2", "3"):
            break
    mode = modes[int(answer) - 1]
    with open(SETTINGS, "w", encoding="utf-8") as f:
        json.dump({"play": mode}, f)
    print("Saved. Run python djmix.py setup to change it.")
    return mode


def setup(args):
    ask_play()


def youtube_id(link):
    """The video id from a youtube.com or youtu.be link, or None."""
    parts = urlsplit(link if "://" in link else "https://" + link)
    host = (parts.hostname or "").lower()
    if host.startswith("www.") or host.startswith("m."):
        host = host.split(".", 1)[1]
    path = [p for p in parts.path.split("/") if p]
    found = None
    if host == "youtu.be" and path:
        found = path[0]
    elif host in ("youtube.com", "youtube-nocookie.com"):
        if path[:1] == ["watch"]:
            found = parse_qs(parts.query).get("v", [None])[0]
        elif len(path) > 1 and path[0] in ("live", "embed", "shorts"):
            found = path[1]
    return found if found and re.fullmatch(r"[A-Za-z0-9_-]{11}", found) else None


PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="generator" content="djmix">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title>
<style>
body {{ max-width: 46rem; margin: 0 auto; padding: 2rem 1rem; text-align: left;
       font: 1.05rem/1.7 system-ui, sans-serif; color: #2a2230; background: #faf7f2; }}
audio {{ width: 100%; position: sticky; top: 0; }}
iframe {{ display: block; width: 100%; aspect-ratio: 16 / 9; border: 0; }}
[hidden] {{ display: none !important; }}
ul {{ list-style: none; padding: 0; }}
li {{ margin: 0 0 .9rem; }}
button {{ font: inherit; min-width: 5rem; cursor: pointer; }}
a {{ color: #7a3fd1; }}
</style>
</head>
<body>
<h1>{title}</h1>

{player}

<p>Press a time to jump there. Names open a YouTube search in a new tab.</p>

<ul>
{main}
</ul>
{extra}
{script}
</body>
</html>
"""


def player_for(args):
    """The player and script for the page, using the saved choice unless --play is given."""
    mode = args.play or saved_play()
    if not mode:
        if not sys.stdin.isatty():
            die("choose how pages play: run python djmix.py setup, or add --play youtube, "
                "backup or audio.")
        mode = ask_play()
    src = html.escape(args.audio_url or quote(os.path.basename(args.mix)))
    if mode == "audio":
        if args.youtube:
            die("your choice is your own audio. Add --play youtube or --play backup to use YouTube.")
        return AUDIO_PLAYER.format(src=src), AUDIO_SCRIPT
    if not args.youtube:
        die("add --youtube LINK with the video your audio came from.")
    video = youtube_id(args.youtube)
    if not video:
        die(f"that is not a YouTube video link: {args.youtube}")
    backup = mode == "backup"
    note = "This page plays from YouTube. On a phone, YouTube stops when the screen turns off."
    if backup:
        note = ("This page plays from YouTube, so the video owner gets the play. On a phone, "
                "YouTube stops when the screen turns off. Play with screen off uses this "
                "site's copy, so YouTube does not count that play. With YouTube Premium, "
                "Open in YouTube gives you both.")
    player = YOUTUBE_PLAYER.format(
        id=video, note=note,
        fallback=" This page plays its own copy." if backup else "",
        buttons='<button id="off" type="button">Play with screen off</button> ' if backup else "",
        audio=f'<audio controls preload="none" src="{src}" hidden></audio>' if backup else "")
    return player, YOUTUBE_SCRIPT.replace("VIDEO_ID", video)


def make_html(args):
    player, script = player_for(args)
    source = beside(args.mix, ".tracks.txt")
    if not os.path.exists(source):
        die(f"no track list yet. Run: python djmix.py list {quote_arg(args.mix)}")
    tracks, unsure = read_tracks(source)
    extra = ""
    if unsure and args.include_unsure:
        extra = ("\n<h2>Heard once, not confirmed</h2>\n\n<ul>\n"
                 + items(unsure) + "\n</ul>\n")
    if not tracks and not (unsure and args.include_unsure):
        if unsure:
            die(f"every line in {source} is marked ?. Listen, remove the ? from "
                "the right ones and run this again, or add --include-unsure.")
        die(f"{source} has no tracks. Add lines like:  12:30 | Artist | Title")
    out = beside(args.mix, ".html")
    if os.path.exists(out):
        with open(out, encoding="utf-8", errors="replace") as f:
            if 'content="djmix"' not in f.read(500):
                die(f"{out} was not made by this tool, so it was not replaced. "
                    "Rename it first.")
    name = args.title or os.path.basename(beside(args.mix, ""))
    with open(out, "w", encoding="utf-8") as f:
        f.write(PAGE.format(title=html.escape(name), main=items(tracks), extra=extra,
                            player=player, script=script))
    print(f"Saved {out} . Tracks confirmed: {len(tracks)}.")
    mode = args.play or saved_play()
    if mode == "backup" and not args.audio_url:
        print("Upload the audio file next to the page. It is the backup copy.")
    if args.youtube:
        print("YouTube does not play on a page opened by double-clicking. To try it, run "
              "python -m http.server in that folder, then open "
              f"http://localhost:8000/{quote(os.path.basename(out))}")
    elif not args.audio_url and mode == "audio":
        print("Keep it next to the audio file.")
    if unsure and not args.include_unsure:
        print(f"{len(unsure)} lines still marked ? were left out "
              "(--include-unsure shows them).")


def check(args):
    need()
    try:
        import shazamio  # noqa: F401
    except ImportError:
        die("shazamio is not installed. Run: pip install -r requirements.txt")
    print("ffmpeg, ffprobe and shazamio are installed.")


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("check", help="test the install").set_defaults(run=check)
    s = sub.add_parser("scan", help="listen to the mix")
    s.add_argument("mix")
    s.add_argument("--step", type=int, default=30, help="seconds between samples (30)")
    s.add_argument("--start", default="0", help="begin here, for example 10:00")
    s.add_argument("--end", help="stop here, for example 20:00")
    s.set_defaults(run=scan)
    l = sub.add_parser("list", help="write the editable track list")
    l.add_argument("mix")
    l.set_defaults(run=make_list)
    a = sub.add_parser("at", help="re-check one moment")
    a.add_argument("mix")
    a.add_argument("time", help="for example 11:01")
    a.set_defaults(run=at)
    sub.add_parser("setup", help="choose how your pages play").set_defaults(run=setup)
    h = sub.add_parser("html", help="make a clickable page")
    h.add_argument("mix")
    h.add_argument("--title")
    h.add_argument("--youtube", metavar="LINK", help="the YouTube video of this mix")
    h.add_argument("--play", choices=list(PLAY_MODES),
                   help="override your saved choice for this page")
    h.add_argument("--audio-url", help="web address of your own hosted audio")
    h.add_argument("--include-unsure", action="store_true")
    h.set_defaults(run=make_html)
    args = ap.parse_args()
    try:
        if is_url(getattr(args, "mix", "")):
            if args.run is make_html:
                args.audio_url = args.audio_url or args.mix  # the page plays it from there
                args.mix = url_name(args.mix)
            else:
                args.mix = fetch(args.mix)
        result = args.run(args)
        if asyncio.iscoroutine(result):
            asyncio.run(result)
    except KeyboardInterrupt:
        sys.exit("\nStopped. Run the same command to continue.")


if __name__ == "__main__":
    main()
