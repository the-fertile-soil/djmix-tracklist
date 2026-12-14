# djmix-tracklist design (2026-12-13)

## Problem
DJs and event hosts have hours long recordings and no track list. Listeners ask
what a song is. Doing it by ear takes a long time.

## Criteria
Must: a non developer can follow the README on Mac, Linux or Windows; free; a
stopped run resumes; wrong matches are easy to see and fix; output is a list
and a clickable page. Nice: no accounts or API keys. Out of scope: perfect
identification, hosting, a web interface.

## Plan
One file, `djmix.py`.

    audio -> ffmpeg (12 s sample every 30 s) -> Shazam (shazamio, one at a time)
          -> mix.hits.jsonl (append only) -> list -> mix.tracks.txt
          -> person listens and edits -> html --youtube LINK -> mix.html (youtube, backup or audio; saved choice)

`at` re-checks five samples around one time and saves nothing.

Lookups use a new client each time, a 15 s timeout, a 4 s pause, a 45 s wait
after a failure, and stop after 8 failures in a row. Hits of one artist and
title within 150 s count as one play, even if other matches fall between.
Hits at least 25 s apart confirm a track; others are marked `?`. A reply
without a `matches` field counts as a failure, not as no match. The library's
own retries are off.

## Alternatives
- [mix-id](https://www.pkgstats.com/pkg:mix-id) and
  [tracklistify](https://github.com/betmoar/tracklistify): existing command line
  tools. Not tested by us. Try them if this one does not suit you.
- [TrackSniff](https://www.digitaldjtips.com/?p=2797029): hosted, free tier has
  monthly and length limits.
- Why keep this one: small enough to read, and built around correcting by hand.

## Risks
Shazam access is unofficial and may break. Matches can be wrong. Very short
layers can fall between samples. Rollback: the previous version is in git history.

## Open
No measured accuracy figure. Windows steps are untested. Tests cover the
list logic only (`python -m unittest discover tests`).

## Reviews
Three fresh readers (2026-12-13). Accepted: refused requests, hidden retries,
stale results, overwriting edits and pages, weak confirmation, bad `--start`,
odd file names. Rejected for now: a second recognition service, pinning every
dependency.

## Steps
See README.md, which is the tested order of use.
