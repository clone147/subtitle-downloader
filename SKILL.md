---
name: subtitle-downloader
description: >
  Download subtitles for movies and TV shows in any language. Supports multiple
  sources: OpenSubtitles.org (browser download), subliminal CLI, napiprojekt API
  (Polish subtitles via MD5 hash). Auto-detects movie from directory/filename,
  finds matching subtitles, downloads and places them next to the video file.
  Triggers on: "napisy", "subtitles", "pobierz napisy", "download subtitles",
  "srt", "znajdz napisy", "find subtitles".
user-invokable: true
argument-hint: "[language] [path-to-video]"
allowed-tools: Read, Grep, Glob, Bash, WebFetch, WebSearch, Agent, mcp__claude-in-chrome__tabs_context_mcp, mcp__claude-in-chrome__tabs_create_mcp, mcp__claude-in-chrome__navigate, mcp__claude-in-chrome__computer, mcp__claude-in-chrome__find, mcp__claude-in-chrome__javascript_tool, mcp__claude-in-chrome__read_page
metadata:
  author: tomek
  version: "1.0.0"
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
