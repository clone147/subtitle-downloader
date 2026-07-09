---
name: subtitle-downloader
description: >
  Download subtitles for movies and TV shows in any language. Supports multiple
  sources: OpenSubtitles.org (browser download), subliminal CLI, napiprojekt API
  (Polish subtitles via MD5 hash). Auto-detects movie from directory/filename,
  finds matching subtitles, downloads and places them next to the video file.
  When no Polish subtitles exist anywhere, offers a local AI translation
  fallback: installs LM Studio if missing, downloads a translation model
  (EuroLLM-9B), fetches subtitles in two other languages and translates them
  to Polish with the bundled scripts/srt_translate.py.
  Triggers on: "napisy", "subtitles", "pobierz napisy", "download subtitles",
  "srt", "znajdz napisy", "find subtitles", "przetlumacz napisy",
  "translate subtitles".
user-invokable: true
argument-hint: "[language] [path-to-video]"
allowed-tools: Read, Grep, Glob, Bash, WebFetch, WebSearch, Agent, mcp__claude-in-chrome__tabs_context_mcp, mcp__claude-in-chrome__tabs_create_mcp, mcp__claude-in-chrome__navigate, mcp__claude-in-chrome__computer, mcp__claude-in-chrome__find, mcp__claude-in-chrome__javascript_tool, mcp__claude-in-chrome__read_page
metadata:
  author: tomek
  version: "1.1.0"
  category: media
---

# Subtitle Downloader

**Invocation:** `/subtitle-downloader $1 $2`
- `$1` = language code (default: `pl` for Polish). Examples: `pl`, `en`, `es`, `de`, `fr`
- `$2` = path to video file or directory containing video (default: current working directory)

## Strategy (ordered by priority)

### 1. Detect video file
- If `$2` is a directory, find `.mp4`, `.mkv`, `.avi` files in it
- Extract movie name, year, and release info from filename
- Check if subtitles in target language already exist (`.LANG.srt` pattern)

### 2. Try subliminal CLI (fastest, automated)
```bash
# Install if needed
pip3 install subliminal 2>/dev/null

# Force download in target language
subliminal download -l LANG -f "VIDEO_FILE"
```
- Check if downloaded file is actually in the target language (read first few lines)
- subliminal searches: opensubtitles, podnapisi, addic7ed, tvsubtitles

### 3. Try napiprojekt API (best for Polish)
Only for Polish (`pl`) subtitles:
```bash
# Get MD5 of first 10MB
HASH=$(dd if="VIDEO_FILE" bs=10485760 count=1 2>/dev/null | md5)

# Query napiprojekt
curl -s -d "mode=1&client=pynapi&id=${HASH}&downloaded_subtitles_id=${HASH}&downloaded_subtitles_txt=1&downloaded_subtitles_lang=PL" \
  "http://napiprojekt.pl/unit_napisy/dl.php" -o /tmp/napi_response.txt
```
- If response starts with "NPc0" = not found
- Otherwise decode and save

### 4. Browser download from OpenSubtitles.org (most reliable fallback)
This is the most reliable method when automated tools fail:

```
Step 1: Search OpenSubtitles
- Navigate to: https://www.opensubtitles.org/pl/search/sublanguageid-LANG/moviename-MOVIE+NAME
- Or use IMDB ID: https://www.opensubtitles.org/pl/search/sublanguageid-LANG/idmovie-IMDB_ID

Step 2: Find matching release
- Look for subtitle matching the video release (YTS, YIFY, WEBRip, BluRay, etc.)
- Prefer most downloaded subtitle (highest download count)

Step 3: Go to subtitle detail page
- Click on the movie title link (NOT the direct download icon)
- On detail page, click "Pobierz (beta)" link — this links to opensubtitles.COM
  URL pattern: https://www.opensubtitles.com/pl/subtitles/legacy/SUBTITLE_ID/download
- This triggers an actual browser download (zip file)

Step 4: Extract and place
- Find downloaded zip in ~/Downloads/
- Unzip to /tmp/
- Copy .srt file to video directory with naming: VIDEONAME.LANG.srt
```

### 5. Alternative sources to try via browser
- subdl.com: `https://subdl.com/en/subtitle/sd{ID}/MOVIE`
- napisy24.pl: `https://napisy24.pl/szukaj?szukaj=MOVIE+NAME` (requires login for download)

### 6. Fallback: local AI translation via LM Studio (when target-language subs don't exist)

When steps 2-5 find NO subtitles in the target language anywhere (typical for
niche films without Polish distribution), **propose this to the user** — don't
start silently, model downloads are multi-GB. Once approved, run the whole
pipeline autonomously:

#### 6.1 Download source subtitles in TWO other languages
- Primary source: the film's **original language** (e.g. `fr` for a French film) —
  it's the actual script, not already a translation, and typically has more cues
  (FR had 1667 vs EN 1578 for the same film — EN dropped ~90 lines)
- Reference: **English** (or another available language) — used by the model to
  disambiguate idioms, speaker gender, wordplay
- Use steps 2-5 above with those language codes

#### 6.2 Ensure LM Studio + lms CLI + server
```bash
# CLI present? (GUI installs it at ~/.lmstudio/bin/lms)
which lms || ls ~/.lmstudio/bin/lms

# LM Studio app missing entirely? Install via Homebrew, then bootstrap CLI
brew install --cask lm-studio
open -a "LM Studio" && sleep 5
~/.lmstudio/bin/lms bootstrap

# Server responding?
curl -s --max-time 5 http://localhost:1234/v1/models || lms server start
```

#### 6.3 Download translation model
Recommended: **EuroLLM-9B-Instruct** — trained on all 24 EU languages, Polish
and French are first-class. Small (9B), fast, and better at EU-language MT than
generic models several times its size.
```bash
lms get "https://huggingface.co/bartowski/EuroLLM-9B-Instruct-GGUF@Q8_0" --gguf -y
```
Hard-won lessons:
- Repo `lmstudio-community/EuroLLM-9B-Instruct-GGUF` does NOT resolve in the
  lms registry — use the full bartowski HuggingFace URL
- Auto-select picks the lowest quant (Q4_K_S) — **pin `@Q8_0` explicitly**;
  on machines with >=16 GB RAM there's no reason to go lower
- Classic MT models (NLLB-200, madlad400, opus-mt) are encoder-decoder —
  llama.cpp/MLX **cannot serve them at all**; don't waste time trying
- Alternative for >=48 GB RAM: `lms get google/gemma-3-27b --mlx -y` (QAT 4-bit
  is fine — it's Google's official quant-aware checkpoint), but it's ~16 GB
  vs ~10 GB and the quality gain for subtitles is negligible

Download watchdog (the lms downloader CAN hang on a dead socket):
- Poll `du -sm ~/.cache/lm-studio/models/...` every ~30 s; if the size freezes
  for >2 min, check `lsof <file>.part` — the **LM Studio GUI app** (not the
  `lms get` process) may hold the file handle, so killing `lms get` won't help
- Verify it's not the network: `curl -r 0-8000000 -o /dev/null -w "%{speed_download}"`
  against the same HuggingFace URL; if curl is fast, restart the download
  (`.part` files resume from where they stopped)

#### 6.4 Load model and translate
Use the bundled script — it never sends timecodes to the model, so sync
cannot break: `scripts/srt_translate.py` (relative to this skill's directory).
```bash
lms load eurollm-9b-instruct --gpu max --context-length 8192 -y

python3 SKILL_DIR/scripts/srt_translate.py \
  "MOVIE.fr.srt" "MOVIE.pl.srt" \
  --model eurollm-9b-instruct --batch 20 \
  --src-lang fr --ref "MOVIE.en.srt" --ref-lang en
```
- Expect ~2-3 cues/s on Apple Silicon → ~10-15 min for a feature film;
  run with nohup/background and poll the log
- **Smoke-test first**: run the script on the first ~10 cues (head of the SRT)
  before the full pass, to catch API/schema issues cheaply
- The script forces output structure via `json_schema` with exact keys and
  `additionalProperties: false` — LM Studio rejects `response_format:
  {"type":"json_object"}`, only `json_schema` works
- Line-break markers (`\N`) are restored deterministically in code (`rewrap`),
  never trusted to the model
- The reference language is sent as a SEPARATE context block after the main
  payload — nesting `{"src","ref"}` objects per cue confuses 9B models into
  translating the ref and mangling markers; don't restructure this

#### 6.5 Post-translation QA (mandatory)
1. Cue count and timecodes must be **identical** to the source SRT
2. Scan for runaway generations: any cue with `len(pl)/len(src) > 2` is a
   repetition loop (greedy decoding artifact) — re-translate those cues
   individually with `temperature≈0.7` and validate length before accepting
3. Scan for untranslated source-language leftovers (regex for common
   source-language stopwords)
4. Report length distribution (median/p99) as sanity check

## File naming convention
Place subtitle file next to video with language suffix:
```
VIDEO_NAME.srt          = original/default subtitles
VIDEO_NAME.pl.srt       = Polish
VIDEO_NAME.en.srt       = English
VIDEO_NAME.es.srt       = Spanish
```

## Post-download verification
1. Read first 20 lines of downloaded .srt
2. Verify it contains text in the target language (not English or other)
3. Verify SRT format (numbered entries with timestamps `HH:MM:SS,mmm --> HH:MM:SS,mmm`)
4. Report to user: source, translator (if known), sync warning if release doesn't match exactly

## Important notes
- OpenSubtitles.org has bot protection — direct curl/fetch often returns 403
- The "Pobierz (beta)" button on opensubtitles.org links to opensubtitles.COM which actually downloads
- Always check ~/Downloads/ for zip files after browser clicks
- Subtitle zip files from OpenSubtitles include .nfo metadata files
- If sync issues are expected (different release), warn the user
- subliminal may download English subs even when requesting another language — always verify
- Don't trust `SWESUB`/`NLSUB` etc. in release names — verify with
  `ffprobe -show_streams`; the tag often lies and the container has no subtitle track
- AI-translated subtitles: always tell the user the file is a machine
  translation (source language + model) in the final report
