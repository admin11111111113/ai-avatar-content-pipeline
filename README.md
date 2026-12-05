# AI-Avatar Content Pipeline

An end-to-end autopilot for a short-video channel hosted by an **AI-generated presenter** (a HeyGen avatar).
Every hour it finds videos that are currently going viral, writes a reaction/breakdown script with an LLM,
renders the avatar reading it, edits a finished 9:16 Short (subtitles, picture-in-picture, animated cards, SFX),
schedules it on YouTube, TikTok, Instagram, Facebook and Telegram, then measures views and retention and feeds
what it learned back into the next day's scripts.

It ran unattended as a real channel in two languages (RU and a separate US-English channel), plus 9–11 minute
long-form compilations. This repository is a sanitized showcase of that production code.

> The presenter is a synthetic HeyGen avatar. Every upload is flagged as AI / altered content on each platform
> (YouTube "altered or synthetic content", TikTok "AI-generated", Instagram/Facebook "AI info" label) by the publishers.

---

## Architecture

```
                    ┌──────────────────────── hourly (Windows Task Scheduler) ────────────────────────┐
                    │                                                                                  │
  YouTube ──yt-dlp──► find_viral.py ──► write_plan.py ──► hg_make.py ──► edit.py ──► pilot.py ──► pub_*.py ──► YouTube / TikTok /
  (channels +        "outlier score"     LLM script        HeyGen avatar   ffmpeg edit   queue &       browser       Instagram / Facebook
   searches)         views / channel     + moves.py         render via      subtitles,    time slots    automation    (Playwright over CDP)
                     median              + script_lab.py    browser, with   PiP, cards,                 + Telegram Bot API / cloud scheduler
                                         (hook by           credit guard    SFX, FX
                                          retention)        (heygen_budget)
                    │                                                                                  │
                    │    ┌───────────────── analytics feedback loop (every 3 h / daily) ───────────────┘
                    │    ▼
                    │  stats.py ──► retention.py ──► daily LLM review (analysis.json) ──┐
                    │  views per video,  YouTube/TikTok Studio:     what works / fails,  │
                    │  per platform      "stayed to watch", avg %   script tips, which   │
                    │                                               tone/layout/subs win │
                    └───────────────────────────────────────────────────────────────────┘
                         ▲ topics_more / topics_less, apply{tone, layout, sub_style, cta},
                         │ script_tips, platform_tips  ──► injected into next prompts and picks

  en_pilot.py / en_make.py — separate US channel (own sources, NY time slots, English adaptation)
  long.py — 9–11 min 16:9 "Top 10 viral videos and why" compiled from the best Shorts
  bank.py — spends leftover monthly avatar credits on raw renders before they expire
  cleanup.py / tabs.py / winpos.py / worktab.py — housekeeping: disk, browser tabs, off-screen windows
```

## Stages

| Stage | Module(s) | What it does |
|---|---|---|
| Trend research | `find_viral.py` | Pulls the latest Shorts of ~40 channels and keyword searches via `yt-dlp`; scores each by **outlier factor** = views / channel median; staged widening (21 → 45 → 120 days, lower view thresholds) so there is always a candidate; ban-word and topic filters; 1-hour result cache with a 2-day fallback when YouTube throttles. |
| Topic selection | `pilot.py` | Re-ranks candidates using yesterday's analysis (`topics_more`/`topics_less`), authors of our own hits, configurable boost/stop lists, freshness for the evening slot, no two videos in a row from one author, and a keyword-overlap duplicate check against the last 40 videos. |
| Script writing | `write_plan.py`, `moves.py`, `script_lab.py` | Downloads the clip, extracts 6 frames and a Whisper transcript, then asks Claude (multimodal, reads frames) for a JSON plan: voice-over text, hook, on-screen cards anchored to spoken words, SFX, emoji FX, per-platform captions, Telegram long-post. Groq is the fallback writer. Every plan is validated (word count, every card/sound must sit on a word that is actually spoken). |
| Avatar render | `hg_make.py`, `hg_download.py` | Drives the HeyGen web editor through Playwright: opens a template project, swaps the avatar "look", pastes the script, enforces the cheapest motion engine and voice speed, submits, waits, downloads. Detects stale downloads by MD5, empty frames, lost logins, and never re-submits a render that was already paid for. |
| Editing | `edit.py`, `cards.py`, `cards_pro.py`, `fx.py` | Word-level timing (Groq Whisper aligned to the script with `difflib`, local faster-whisper fallback); 16 subtitle styles rendered as ASS; reaction layouts (split / side / picture-in-picture circle that **moves to the calmest region of the source video**, computed from a motion map); animated HTML cards rendered frame-by-frame in headless Chromium; emoji particle FX; SFX library with per-video novelty; loudness-normalised source audio; A/V length guard. |
| Scheduling & publishing | `pilot.py`, `pub_yt.py`, `pub_tt.py`, `pub_ig.py`, `pub_fb.py`, `pub_vk.py`, `pub_tg.py` | Time-slot queue (Moscow time for RU, New York for EN), reserve buffer for the "fresh" evening slot, platform-specific scheduling windows (TikTok max 10 days ahead), catch-up for missed slots up to 48 h, pinned YouTube comment after release, Telegram posts scheduled in a Cloudflare Worker so they go out even when the PC is off. |
| Analytics | `stats.py`, `retention.py`, `measure.py` | Collects subscribers and per-video views from yt-dlp and from each platform's Studio UI, retention metrics ("stayed to watch" %, avg view duration, full-watch %) from YouTube/TikTok Studio, with guards against half-loaded pages (views never silently decrease). |
| Feedback loop | `stats.py` (`analyze`), `script_lab.py` | Once a day an LLM gets per-video tables (topic, source, tone, layout, subtitle style, CTA type, views per hour, retention) plus its own previous advice and must say which advice worked. Its structured output is applied automatically in 2 of 3 next videos; the third keeps exploring. |
| Long-form | `long.py` | Picks the 10 best Shorts, writes a 1,500-word countdown script with retention bridges, renders 10 avatar segments, edits each, places them in a 16:9 frame with side captions, concatenates, builds a thumbnail and uploads with chapters. |
| Budget & housekeeping | `heygen_budget.py`, `bank.py`, `cleanup.py`, `tabs.py`, `winpos.py`, `worktab.py` | See below. |

## Notable engineering

**Credit budget guard (`heygen_budget.py`).** Avatar credits are a monthly allowance that resets on a fixed day. Every hour the
remaining balance is logged; the real cost per video is computed from the balance drop divided by videos actually built
(not a guessed constant). If the slot plan would spend more than `remaining / days_to_reset`, the daily build cap is cut and split
proportionally between the RU and EN channels; when the pace is safe again the cap is lifted. Hysteresis stops it from
flapping on ±0.1 credit. `bank.py` does the opposite at the end of a cycle: it spends credits that would otherwise expire on
raw renders (editing deferred, no credits needed), widening the topic search step by step instead of giving up.

**Retention-based hook selection (`script_lab.py`, `moves.py`).** Each script gets a random combination of structure × hook type ×
humor device × psychology "lens" × delivery, never repeating any axis from the last 8 videos. Hook types are then weighted by
how well they actually held viewers: for every published video the YouTube Studio "stayed to watch" percentage is joined
back to the hook type used, smoothed toward a prior (so new hook types still get tried), and sampled with
`exp((score - prior) / 5)` weights. Hook types with ≥2 videos under 45 % are dropped. The best and worst opening lines with
their numbers are pasted into the writer prompt as examples of what to learn from. A rule-based scorer flags weak first lines
(length, concrete object, number, contrast, cliché openers, LLM "slop" phrases).

**Analytics feedback loop into prompts (`stats.py` → `pilot.py` / `write_plan.py`).** The daily review returns JSON:
`topics_more`, `topics_less`, best source pool, `apply` (tone / PiP layout / subtitle style / CTA type chosen strictly from
the values the pipeline understands), `script_tips` and per-platform caption tips. These flow straight into candidate
ranking and into the writer prompt. Title templates are rotated and a regex blocks formulaic titles after the channel got
de-ranked for repetitive ones.

**Multi-platform scheduling.** One rendered file, five destinations, each with its own caption style and its own rules:
YouTube/TikTok/Instagram scheduled natively in their web UIs, Facebook Reels as a Page, Telegram via a cloud scheduler
(video pushed to a private storage chat, only the `file_id` goes to the Worker to dodge slow uploads). Each publisher verifies
the post actually appeared (Studio list, content library, scheduled tab) before marking it done, and state is saved after
every single upload so a crash never double-posts.

**Browser automation over CDP, off-screen (`pilot_common.py`, `winpos.py`, `worktab.py`, `tabs.py`).** No platform API keys
are needed for publishing: persistent Chrome profiles (one per account group) are driven by Playwright through the
DevTools protocol. Windows are parked at `-32000,-32000` with background throttling disabled, so automation never steals focus;
a window is shown only when a human has to log in, via a centered OK/Cancel prompt. Hung Chrome instances are detected
(port open, CDP dead) and restarted with the same profile. `worktab.py` monkey-patches `BrowserContext.new_page` so each
script reuses one work tab instead of spawning dozens, and `tabs.py` closes duplicates at the end of every run.
Large uploads (>50 MB) bypass the CDP transfer limit with `DOM.setFileInputFiles` on a local path.

**Cleanup of old renders (`cleanup.py`).** Four days after a video goes live its heavy files (raw avatar render, intermediate
clips, final mp4, frames) are deleted; JSON plans and logs are kept because later stages (EN adaptation, long-form, script
analytics) read them. Long-form sources are deleted only after the upload URL is recorded. `pilot.py` also auto-cleans
temp folders when the system drive drops below 3 GB.

**Reliability details.** Single global file lock shared by all entry points (RU, EN, long-form, bank, manual measure) because they
share one HeyGen browser; a watchdog kills a run that exceeds its time budget; resumable work directories so a crash after
the paid render resumes at editing; alerts only when the same problem persists for 3 runs in a row; failure snapshots
(screenshot + page text) in `diag/`.

## Repository layout

```
config.py              config loader (config.json → falls back to config.example.json)
config.example.json    all personal values as placeholders: channel ids, handles, profiles, key files, slots, lists
pilot.py               RU orchestrator (hourly)        en_pilot.py / en_make.py   EN channel
pilot_common.py        state, logging, alerts, Chrome/CDP, LLM clients (Claude CLI, Groq)
find_viral.py          trend research                  write_plan.py / moves.py / script_lab.py   scripting
hg_make.py             HeyGen render via browser       hg_download.py   manual download helper
edit.py                ffmpeg editor                   cards.py / cards_pro.py / fx.py   overlays
pub_*.py               publishers                      stats.py / retention.py / measure.py   analytics
heygen_budget.py       credit pacing                   bank.py   spend expiring credits
long.py                long-form video                 cleanup.py / tabs.py / winpos.py / worktab.py / logins.py   housekeeping
stock.py, ig_cta.py    optional: stock b-roll via an external engine, Instagram-only CTA overlay
```

## How to run

Requirements: Windows (uses `msvcrt` file locks, `winreg`, PowerShell dialogs), Python 3.12+, `ffmpeg`/`ffprobe` on PATH,
Google Chrome, the [Claude Code](https://docs.anthropic.com/en/docs/claude-code) CLI logged in (script writing and daily review),
a Groq API key (Whisper transcription, fallback writer), a HeyGen account with a template project.

```bash
pip install -r requirements.txt
playwright install chromium            # used for rendering animated cards
cp config.example.json config.json     # fill in ids, handles, profile folders, key-file paths, HeyGen template URLs
echo YOUR_TELEGRAM_BOT_TOKEN > tg_token.txt
```

1. Start Chrome once per profile with `--remote-debugging-port=<heygen_cdp|social_cdp|en_cdp>` and log in to HeyGen and the
   social platforms (`python logins.py` reports which logins are present).
2. Try single stages:
   ```bash
   python find_viral.py wide                      # print top viral candidates
   python write_plan.py <youtube_short_id>        # write one plan
   python edit.py plans/n1.json                   # edit from a plan
   python script_lab.py                           # hook-type scores from your own retention data
   ```
3. Run the full cycle once, without publishing: `python pilot.py --no-publish` (or `--no-make` to only publish/measure).
4. Schedule `pilot.py` hourly and `en_pilot.py` hourly at a different minute (Task Scheduler). Long-form: `python long.py 1 --en`.

Notes: code comments and the LLM prompts are in Russian (the primary channel was Russian-language); the EN pipeline prompts are in English.
`stats.py` also reads the state of a sibling autopilot (`paths.sister_autopilot_dir`) to review two channels side by side; without it those
parts are simply skipped.
