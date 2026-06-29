# Source Transcripts

English listening kaynak linkleri ve shadowing takip sitesi.

## Kaynaklar

- Randall's ESL Lab
- TalkEnglish Full Lesson Index
- ESL Fast
- DailyESL
- Listen A Minute
- Listen in English

## Link katalogu cekme

Randall tum aday linkler:

```bash
python3 tools/import_sources.py --source randall --limit-per-source 498 --max-pages-per-source 550 --link-only
```

Randall + TalkEnglish Full Lesson Index:

```bash
python3 tools/import_sources.py --source randall --source talkenglish --limit-per-source 2000 --max-pages-per-source 2500 --link-only
```

Randall + TalkEnglish + ESL Fast:

```bash
python3 tools/import_sources.py --source randall --source talkenglish --source eslfast --limit-per-source 4000 --max-pages-per-source 2500 --link-only
```

Randall + TalkEnglish + ESL Fast + DailyESL:

```bash
python3 tools/import_sources.py --source randall --source talkenglish --source eslfast --source dailyesl --limit-per-source 4000 --max-pages-per-source 2500 --link-only
```

Randall + TalkEnglish + ESL Fast + DailyESL + Listen A Minute:

```bash
python3 tools/import_sources.py --source randall --source talkenglish --source eslfast --source dailyesl --source listenaminute --limit-per-source 4000 --max-pages-per-source 2500 --link-only
```

Tum kaynaklar:

```bash
python3 tools/import_sources.py --source randall --source talkenglish --source eslfast --source dailyesl --source listenaminute --source listeninenglish --limit-per-source 4000 --max-pages-per-source 2500 --link-only
```

Kucuk test:

```bash
python3 tools/import_sources.py --source randall --limit-per-source 30 --link-only
```

Tek kaynak:

```bash
python3 tools/import_sources.py --source talkenglish --limit-per-source 2000 --link-only
```

## Calistirma

```bash
python3 -m http.server 8020
```

Sonra ac:

```text
http://localhost:8020/
```

Shadowing kayitlari tarayicinin localStorage alaninda tutulur.
