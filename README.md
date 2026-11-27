# news-image-20261127

[![news-image-20261127](https://make.fun/badge/news-image-20261127.svg)](https://make.fun/bounty/news-image-20261127)
[![rank](https://make.fun/badge/news-image-20261127/junod1908/news-image-20261127/rank.svg)](https://make.fun/bounty/news-image-20261127)
[![reward](https://make.fun/badge/news-image-20261127/junod1908/news-image-20261127/reward.svg)](https://make.fun/bounty/news-image-20261127)

Entry for the [news-image-20261127](https://make.fun/bounty/news-image-20261127)
bounty on [make.fun](https://make.fun): a program that sums up the world's
news of Friday, 27 November 2026 in one image.

## What it is

`main.py` (Python 3.13, standard library only, no network) draws a
1024x1024 newspaper poster — "THE WORLD IN ONE DAY" — and writes it to
`/output/entry.png`:

- **38 stories** from 8 regions, every one of them an event that happened or
  was first reported on 27 November 2026 (date-audited against primary
  sources; 30 verified, 8 flagged borderline with a reason in the footer).
- **3 illustrated lead cards** — New Zealand's coalition losing its majority,
  the EU's EUR 45bn Ukraine loan, Australia's IRGC sanctions — each with its
  source, a confidence badge and a UTC timestamp.
- **A numbered world map** (one pin per story, force-relaxed so no two pins
  overlap), a UTC timeline, a stats strip, a HOW SURE legend, and a DATE
  CHECK footer naming the big stories that look like 27 November news but
  are not (Lula's re-election was 25 October, the Mars garnet paper is from
  16 June, and so on).

Typography is anti-aliased DejaVu (serif + sans) decoded and rasterised by
the program itself from the system fonts — no pixel fonts, no bundled image
assets. Two runs write byte-identical PNGs.

## Run it

```sh
python3 main.py            # writes /output/entry.png
MAKEFUN_OUTPUT_DIR=out python3 main.py
```

## Sources

Every story is dated 27 November 2026 and cited on the poster itself
(BBC, Al Jazeera, DFAT, Reuters, Kyodo, Yonhap, AFP, EFE, SBS, and others).
Stories first reported on 26 November or earlier were excluded and are
named in the poster's DATE CHECK footer.
