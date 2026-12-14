# djmix-tracklist

Turn a long DJ mix or live set into a timestamped track list, then into a web
page where each time jumps to that point in the mix.

The tool cuts short samples from your recording, asks Shazam what each one is,
and writes a list that **you check and correct**. It gets many tracks right. It
also gets some wrong, so treat its list as a first draft.

## Choose how your page plays

The first time you make a page, the tool asks which you want, and remembers it.
Change it with `python djmix.py setup`, or for one page with `--play`.

| Choice | What listeners get | Needs |
| --- | --- | --- |
| `youtube` | Plays from YouTube. The video owner gets the plays. | The video link |
| `backup` | Plays from YouTube. If YouTube is unavailable, plays your copy. A **Play with screen off** button also uses your copy. | The video link, the audio file, and the right to publish it |
| `audio` | Plays your audio file only. | The right to publish it |

On a phone, YouTube stops when the screen turns off. **Play with screen off**
keeps playing, but YouTube does not count that play. Listeners with YouTube
Premium can use **Open in YouTube** to get both.

A video can be removed because its owner objects. Keep and publish a copy only
with permission. The tool does not download anything from YouTube.

## Before you start

- A fingerprint of each 12 second sample is sent to Shazam, through the unofficial
  [shazamio](https://github.com/shazamio/ShazamIO) library. It can change or
  stop working at any time. Do not use it on audio you must keep private.
- It is slow on purpose. In our test, 10 minutes of audio took about 4 minutes
  to scan. Allow 45 minutes or more for a 2 hour mix.
- Only publish recordings that you have the right to publish.

## Install

You need Python 3.10 or newer and ffmpeg.

| System | Get Python and ffmpeg |
| --- | --- |
| Mac, with [Homebrew](https://brew.sh) | `brew install python ffmpeg` |
| Ubuntu or Debian | `sudo apt install python3 python3-venv ffmpeg` |
| Windows | `winget install Python.Python.3.12 Gyan.FFmpeg`, then open a new terminal |

Get the code from the
[project page](https://thefertilesoil.org/dj-mix-track-list/), unzip it, and
open a terminal in the `djmix-tracklist` folder. Then, on Mac or Linux:

```
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python djmix.py check
```

On Windows (PowerShell), use these two lines in place of the `python3 -m venv`
and `source` lines:

```
py -m venv .venv
.venv\Scripts\Activate.ps1
```

If PowerShell refuses to run the script, run
`Set-ExecutionPolicy -Scope Process RemoteSigned` first.

`check` should say that everything is installed. In a new terminal, go back to
the folder and activate `.venv` again before you use the tool.

## Make a track list

Use the path to your own file in place of `mix.mp3`. Put quotes around names
with spaces.

You can also give a direct link to an audio file in place of `mix.mp3`, in
quotes. The tool downloads it once into the folder you are in. It does not
download from YouTube. In `html`, the same link becomes the audio the page uses
for `backup` or `audio`.

**1. Try 10 minutes first.**

```
python djmix.py scan mix.mp3 --end 10:00
```

**2. Scan the whole mix.** It takes a sample every 30 seconds and saves each
result as it goes, in `mix.hits.jsonl`. If it stops, run it again and it
continues. Samples that failed are retried.

```
python djmix.py scan mix.mp3
```

**3. Write the list.**

```
python djmix.py list mix.mp3
```

This makes `mix.tracks.txt`, one track per line:

```
17:30 | Maurice Aymard & Jeep | Mellocoton (Manoo Remix)
? 25:30 | Stones & Bones | Amahloni (feat. TOSHI) [Eyeronik Remix]
```

A `?` means the track was heard only once.

**4. Listen and correct.** Open `mix.tracks.txt` in any text editor. Remove the
`?` from lines that are right, delete lines that are wrong, and add what the
tool missed. To ask again about one moment:

```
python djmix.py at mix.mp3 11:01
```

`at` checks up to five samples around that time, prints what each one heard,
and changes no files.

**5. Make the page.**

```
python djmix.py html mix.mp3 --title "My mix" --youtube "https://www.youtube.com/watch?v=VIDEO_ID"
```

This makes `mix.html`, using your choice from
[Choose how your page plays](#choose-how-your-page-plays). Use the video your
audio came from, so the times line up. With `backup` or `audio`, upload the
audio file next to the page, or give its address with `--audio-url https://...`.
With `audio`, leave out `--youtube`.

YouTube does not play on a page opened by double-clicking. To try it, run
`python -m http.server` in that folder and open
`http://localhost:8000/mix.html`. That test server cannot jump within your
audio copy. A real website can.

Lines still marked `?` are left out unless you add `--include-unsure`. Artist
and title links open a YouTube **search**, so
they never point at a guessed video.

## What goes wrong, and what to do

These all happened on real mixes.

| You see | Why | What to do |
| --- | --- | --- |
| The wrong track at a time | One sample matched badly, or two tracks were blending | Run `at` for that time, listen, edit the line |
| A track listed that you cannot hear | A short vocal or sample on top of another track | Keep it only if you hear it |
| Nearly every line has `?` | Busy section with quick blends and layers | Scan again with `--step 15` (only new times are checked), then `list` again |
| The same song twice, as two versions | Shazam matched different remixes | Keep the one you hear |
| No match for minutes | Unreleased, edited or very quiet music | Fill it in by hand |
| `failed (TimeoutError)` | The service is slow or limiting you | Wait, then run `scan` again. After 8 failures in a row it stops by itself |

If `mix.tracks.txt` already exists, `list` leaves it alone and writes
`mix.tracks.new.txt`. Copy the lines you want across.

A track loses its `?` when two samples at least 25 seconds apart agree. Even
then it can be wrong.

Times are when the track was **first heard by a sample**, so the real start can
be up to 30 seconds earlier. Adjust the times by hand where it matters.

Do not run several scans at once from one connection. That gets you limited
sooner.

## For AI assistants

[SKILL.md](SKILL.md) describes the workflow in the Agent Skills format.

## Share and improve

MIT licensed. Fork it, change it, and share your version. Ideas: other
recognition services, better handling of blends, vocal detection, a web
interface.

Made by [The Fertile Soil](https://thefertilesoil.org).
