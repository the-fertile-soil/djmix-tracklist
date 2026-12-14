---
name: djmix-tracklist
description: Identify tracks in a long DJ mix and produce a timestamped track list. Use when asked for a track list, "what song is playing at minute X", or to identify songs in a recorded set.
---

# DJ mix track list

Run commands from the folder that holds `djmix.py`. See README.md to install.

1. `python djmix.py check`
2. `python djmix.py scan MIX` (long; rerun to resume or retry failures)
3. `python djmix.py list MIX` writes `MIX.tracks.txt` (the mix name without its extension), or `MIX.tracks.new.txt` if that exists
4. For doubtful times run `python djmix.py at MIX M:SS`
5. Ask the person how the page should play unless `djmix.json` exists: `youtube`, `backup` (YouTube plus their copy, only if they may publish the audio) or `audio`. Then `python djmix.py html MIX --title "..." --play CHOICE --youtube LINK` (no `--youtube` for `audio`)

For "what is playing at M:SS?", run only `at` and report what each sample
heard. If they disagree, say so.

## Rules

- A match is a suggestion, not a fact. Never present it as certain.
- Never remove a `?` yourself. Only the person who listened decides that.
- Report entries marked `?` separately as unconfirmed.
- Never run scans in parallel.
