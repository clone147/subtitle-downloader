# subtitle-downloader

Skill do Claude Code. Mówisz jaki film, jaki język — dostajesz napisy.

## Jak użyć

```
/subtitle-downloader pl
/subtitle-downloader pl /sciezka/do/filmu.mp4
/subtitle-downloader en
```

Bez argumentów bierze bieżący katalog i szuka w nim pliku wideo.

## Co robi

1. Wykrywa film z nazwy pliku (tytuł, rok, release)
2. Próbuje pobrać napisy automatycznie przez `subliminal`
3. Dla polskich napisów odpytuje napiprojekt (hash MD5 pierwszych 10MB)
4. Jak automaty zawiodą — otwiera OpenSubtitles w przeglądarce, znajduje pasujący release i pobiera
5. Jak polskich napisów nie ma nigdzie — proponuje tłumaczenie lokalnym LLM-em:
   instaluje LM Studio (jeśli brak), pobiera model EuroLLM-9B, ściąga napisy
   w dwóch innych językach (oryginał + angielski jako referencja) i tłumaczy
   je na polski skryptem `scripts/srt_translate.py` — timecody nie przechodzą
   przez model, więc synchronizacja nie może się rozjechać

Napisy lądują obok filmu jako `nazwa-filmu.pl.srt`.

## Źródła napisów

- **subliminal CLI** — szybkie, automatyczne, działa bez przeglądarki
- **napiprojekt** — najlepsza baza polskich napisów, szuka po hashu pliku
- **OpenSubtitles.org** — fallback przez przeglądarkę, bo API wymaga konta. Trick: przycisk "Pobierz (beta)" linkuje do opensubtitles.com, które faktycznie daje pobrać zip

## Wymagania

- Claude Code z dostępem do narzędzi przeglądarkowych (chrome MCP)
- Python 3 (do `pip3 install subliminal`)
- Opcjonalnie: `curl`, `md5` (macOS) lub `md5sum` (Linux)
- Do tłumaczenia AI: LM Studio z serwerem na `localhost:1234` (skill
  zainstaluje przez Homebrew, jeśli brak) i ~10 GB na model EuroLLM-9B Q8_0

## Uwagi

Napisy z innego release'u (np. WEB-DL vs WEBRip) mogą mieć lekkie przesunięcia w synchronizacji. Skill o tym ostrzega.

## Licencja

MIT
