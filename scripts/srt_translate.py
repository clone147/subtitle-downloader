#!/usr/bin/env python3
"""Tlumaczy plik SRT na polski przez lokalny model w LM Studio.

Timecody i numeracja nie sa wysylane do modelu - struktura pliku
wyjsciowego jest odtwarzana z oryginalu, wiec synchronizacja nie moze
sie rozjechac niezaleznie od tego, co model zwroci.

Opcjonalnie przyjmuje drugi plik SRT w innym jezyku (--ref) jako material
porownawczy: kwestie sa dopasowywane po nakladaniu sie timecode'ow i model
dostaje obie wersje jezykowe, co pomaga rozstrzygac dwuznacznosci.

Uzycie:
    python3 srt_translate.py wejscie.srt wyjscie.srt [--model ID] [--batch N] \
        [--src-lang fr] [--ref drugi.srt] [--ref-lang en]
"""

import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.request

API = "http://localhost:1234/v1/chat/completions"
TIMECODE = re.compile(r"^\d{2}:\d{2}:\d{2},\d{3}\s*-->\s*\d{2}:\d{2}:\d{2},\d{3}")
TC_PART = re.compile(r"(\d{2}):(\d{2}):(\d{2}),(\d{3})")

# Nazwy jezykow w dopelniaczu, do wstawienia w prompt.
LANG_NAMES = {
    "fr": "francuskiego", "en": "angielskiego", "de": "niemieckiego",
    "es": "hiszpanskiego", "it": "wloskiego", "sv": "szwedzkiego",
    "pt": "portugalskiego", "nl": "niderlandzkiego", "da": "dunskiego",
    "no": "norweskiego", "fi": "finskiego", "cs": "czeskiego",
    "ru": "rosyjskiego", "uk": "ukrainskiego",
}


def build_system(src_lang, ref_lang=None):
    src = LANG_NAMES.get(src_lang, "jezyka zrodlowego")
    rules = f"""Jestes profesjonalnym tlumaczem napisow filmowych z {src} na polski.

Zasady:
- Tlumacz naturalnie i idiomatycznie, tak jak mowia zywi ludzie, a nie doslownie.
- Zachowaj rejestr: wulgaryzmy zostaja wulgaryzmami, formy grzecznosciowe grzecznosciowymi.
- Rozrozniaj formy grzecznosciowe (np. francuskie "vous", niemieckie "Sie"):
  miedzy doroslymi to "pan/pani", chyba ze kontekst wskazuje na liczbe mnoga
  lub bliska zazylosc.
- Napisy musza byc zwiezle - widz ma ~2 sekundy na linijke. Skracaj, nie dodawaj.
- Zachowaj znaczniki HTML (<i>, <b>) doslownie, jesli wystapia.
- Znak \\N oznacza lamanie linii wewnatrz napisu. Zachowaj go dokladnie tam, gdzie byl.
- Nie dodawaj komentarzy, przypisow ani wyjasnien."""

    io_spec = f"""

Dostajesz obiekt JSON: klucz to numer napisu, wartosc to tekst z {src}.
Zwracasz obiekt JSON o DOKLADNIE tych samych kluczach, z wartosciami po polsku.
Zadnego innego tekstu poza JSON-em."""

    if ref_lang:
        ref = LANG_NAMES.get(ref_lang, "drugiego jezyka")
        io_spec += f"""

Po napisach do tlumaczenia moze pojawic sie drugi obiekt JSON oznaczony
"MATERIAL POROWNAWCZY" - te same kwestie z {ref}, dopasowane automatycznie
po czasie (bywaja nieprecyzyjne). NIE tlumaczysz go i NIE przepisujesz.
Sluzy wylacznie do rozstrzygania dwuznacznosci w tekscie z {src}
(idiomy, plec mowiacego, gra slow). Gdy wersje sie roznia, tekst z {src}
jest rozstrzygajacy."""

    return rules + io_spec


def parse_srt(path):
    """Zwraca liste blokow: (numer, timecode, [linie tekstu])."""
    with open(path, "r", encoding="utf-8-sig", errors="replace") as fh:
        raw = fh.read()

    raw = raw.replace("\r\n", "\n").replace("\r", "\n")
    blocks = []
    for chunk in re.split(r"\n{2,}", raw.strip()):
        lines = [l for l in chunk.split("\n") if l.strip()]
        if len(lines) < 2:
            continue
        # Numer moze byc obecny lub nie; timecode jest wyznacznikiem.
        if TIMECODE.match(lines[0]):
            idx, tc, text = len(blocks) + 1, lines[0], lines[1:]
        elif len(lines) >= 2 and TIMECODE.match(lines[1]):
            try:
                idx = int(lines[0].strip())
            except ValueError:
                idx = len(blocks) + 1
            tc, text = lines[1], lines[2:]
        else:
            continue
        if text:
            blocks.append((idx, tc.strip(), text))
    return blocks


def tc_to_ms(tc):
    """Zwraca (start_ms, end_ms) z timecode'u SRT."""
    a, b = TC_PART.findall(tc)[:2]
    to_ms = lambda h, m, s, ms: ((int(h) * 60 + int(m)) * 60 + int(s)) * 1000 + int(ms)
    return to_ms(*a), to_ms(*b)


def match_refs(blocks, ref_blocks):
    """Dopasowuje kwestie referencyjne po nakladaniu sie timecode'ow.

    Zwraca dict: numer kwestii glownej -> tekst referencyjny (lub brak wpisu).
    Dopasowanie po czasie, nie po numerach - liczba kwestii w obu plikach
    prawie nigdy sie nie zgadza (np. FR 1667 vs EN 1578).
    """
    refs = [(tc_to_ms(tc), "\\N".join(text)) for _, tc, text in ref_blocks]
    refs.sort()
    out = {}
    j = 0
    for num, tc, _ in blocks:
        s, e = tc_to_ms(tc)
        while j < len(refs) and refs[j][0][1] <= s:
            j += 1
        best, best_ov = None, 0
        for (rs, re_), rtext in refs[j : j + 4]:
            if rs >= e:
                break
            ov = min(e, re_) - max(s, rs)
            if ov > best_ov:
                best, best_ov = rtext, ov
        if best:
            out[str(num)] = best
    return out


def call_model(payload, model, system, refs=None, retries=4):
    # LM Studio wymaga json_schema. Buduje schemat z dokladnie tymi kluczami,
    # ktore wyslalem - silnik wymusi je na poziomie samplera.
    keys = [str(k) for k in payload]
    schema = {
        "type": "object",
        "properties": {k: {"type": "string"} for k in keys},
        "required": keys,
        "additionalProperties": False,
    }

    user = "NAPISY DO TLUMACZENIA:\n" + json.dumps(payload, ensure_ascii=False)
    if refs:
        user += "\n\nMATERIAL POROWNAWCZY (nie tlumaczyc, tylko kontekst):\n" + json.dumps(
            refs, ensure_ascii=False
        )

    body = json.dumps({
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": 0.2,
        "max_tokens": 4096,
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "napisy", "strict": True, "schema": schema},
        },
    }).encode("utf-8")

    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(
                API, data=body, headers={"Content-Type": "application/json"}
            )
            with urllib.request.urlopen(req, timeout=300) as resp:
                content = json.load(resp)["choices"][0]["message"]["content"]
            # Model bywa gadatliwy - wylusknij pierwszy obiekt JSON.
            match = re.search(r"\{.*\}", content, re.S)
            out = json.loads(match.group(0) if match else content)
            if all(str(k) in out for k in payload):
                return {str(k): out[str(k)] for k in payload}
            last = f"brakuje kluczy: oczekiwano {len(payload)}, dostano {len(out)}"
        except urllib.error.HTTPError as err:
            last = f"HTTP {err.code}: {err.read().decode('utf-8', 'replace')[:300]}"
        except (urllib.error.URLError, json.JSONDecodeError, KeyError, AttributeError) as err:
            last = repr(err)
        time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"model zawiodl po {retries} probach: {last}")


def rewrap(text, want_break, limit=42):
    """Odtwarza lamanie linii, gdy model zgubil marker \\N.

    Model bywa niesolidny w zachowywaniu \\N, wiec nie polegamy na nim:
    dwuliniowosc odtwarzamy deterministycznie z oryginalu.
    """
    if "\\N" in text:
        return text
    text = re.sub(r"\s+", " ", text).strip()
    if not want_break:
        return text

    # Dialog dwoch osob: lamiemy przed drugim myslnikiem.
    dash = re.search(r"\s+([-–—])\s*\S", text[1:])
    if text.lstrip().startswith(("-", "–", "—")) and dash:
        pos = dash.start() + 1
        return text[:pos].strip() + "\\N" + text[pos:].strip()

    if len(text) <= limit:
        return text

    # Lamiemy na spacji najblizszej srodkowi, zeby linie byly rowne.
    mid = len(text) // 2
    spaces = [i for i, c in enumerate(text) if c == " "]
    if not spaces:
        return text
    pos = min(spaces, key=lambda i: abs(i - mid))
    return text[:pos].strip() + "\\N" + text[pos:].strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("dst")
    ap.add_argument("--model", default="eurollm-9b-instruct")
    ap.add_argument("--batch", type=int, default=20)
    ap.add_argument("--src-lang", default="fr", help="kod jezyka pliku zrodlowego")
    ap.add_argument("--ref", help="drugi plik SRT w innym jezyku (material porownawczy)")
    ap.add_argument("--ref-lang", default="en", help="kod jezyka pliku --ref")
    args = ap.parse_args()

    blocks = parse_srt(args.src)
    if not blocks:
        sys.exit(f"blad: nie sparsowano zadnego napisu z {args.src}")
    print(f"wczytano {len(blocks)} napisow z {args.src}", flush=True)

    refs = {}
    if args.ref:
        ref_blocks = parse_srt(args.ref)
        refs = match_refs(blocks, ref_blocks)
        print(
            f"referencja {args.ref}: {len(ref_blocks)} napisow, "
            f"dopasowano {len(refs)}/{len(blocks)} po timecode'ach",
            flush=True,
        )

    system = build_system(args.src_lang, args.ref_lang if args.ref else None)
    translated = {}
    total = (len(blocks) + args.batch - 1) // args.batch
    start = time.time()

    for n, i in enumerate(range(0, len(blocks), args.batch), 1):
        batch = blocks[i : i + args.batch]
        payload = {str(b[0]): "\\N".join(b[2]) for b in batch}
        batch_refs = {k: refs[k] for b in batch if (k := str(b[0])) in refs} or None
        translated.update(call_model(payload, args.model, system, refs=batch_refs))
        done = min(i + args.batch, len(blocks))
        rate = done / max(time.time() - start, 0.1)
        eta = (len(blocks) - done) / max(rate, 0.01)
        print(
            f"  batch {n}/{total} - {done}/{len(blocks)} napisow "
            f"({rate:.1f}/s, eta {eta/60:.1f} min)",
            flush=True,
        )

    repaired = 0
    with open(args.dst, "w", encoding="utf-8") as fh:
        for num, tc, orig in blocks:
            text = translated.get(str(num)) or "\\N".join(orig)
            # Model bywa niekonsekwentny w wielkosci litery markera lamania.
            text = text.replace("\\n", "\\N")
            want_break = len(orig) > 1
            if want_break and "\\N" not in text:
                repaired += 1
            text = rewrap(text, want_break)
            fh.write(f"{num}\n{tc}\n" + text.replace("\\N", "\n").strip() + "\n\n")

    print(
        f"zapisano {args.dst} ({len(blocks)} napisow, {time.time()-start:.0f}s, "
        f"odtworzono lamanie w {repaired} kwestiach)"
    )


if __name__ == "__main__":
    main()
