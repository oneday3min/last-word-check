# last-word-check

**English** · [简体中文](README.zh-CN.md) · [한국어](README.ko.md)

Finds lines in a finished video whose ending never made it to the sound: "I told him to lea" where the script says "I told him to leave".

- Cuts the video's sound into one piece per caption and transcribes each piece alone. The speech model never sees the script.
- Compares only the ending of each line, so a small mishearing in the middle does not stop you.
- On lines with a question mark, checks that the pitch rises at the end.

It runs on your computer. The first run downloads the speech model.

## Use it

You need Python 3.10 or newer and `ffmpeg` on your PATH.

```
pip install -r requirements.txt
python last_word_check.py video.mp4 --lang en
```

On Python 3.14, `pyworld` had no ready-made package when we checked (December 28, 2026), so it is not installed there. Add `--no-questions`, or use Python 3.12 to check questions too. On macOS and Linux, pip may have to build `pyworld` with a C++ compiler.

The captions are read from `video.srt` next to the video, and their text must be the script. If your captions shorten the script or drop question marks, add a text file with one script line per caption:

```
python last_word_check.py video.mp4 --lang en --script script.txt
```

You get `video_last_word.md` (a table with script and heard text side by side) and the same rows in `video_last_word.json`.

## Results

| result | meaning |
|---|---|
| ok | the ending was heard |
| missing | the ending was not heard, or there is no sound at that time |
| question | the ending was heard, but the pitch does not rise, the last syllable drags, or the pitch could not be measured |
| skipped | the caption has no words, such as ♪ |

Exit code 0 means nothing to listen to, 1 means at least one line is `missing` or `question`, 2 means the check could not run.

## How the ending is compared

| script | rule |
|---|---|
| Korean, Japanese, Chinese | the last two characters must be among the last four heard |
| Languages written with spaces | the last word must be one of the last two heard |

The extra room is there because the first word of the next line often leaks in. Numbers match across spellings: 세 살 and 3살, "twenty-five" and "25". Number words are handled for Korean and English only.

## Options

| option | default | |
|---|---|---|
| `--srt FILE` | video name with `.srt` | captions |
| `--script FILE` | caption text | one script line per caption |
| `--lang CODE` | `ko` | spoken language |
| `--model NAME` | `small` | any faster-whisper model |
| `--no-questions` | off | skip the pitch check, `pyworld` is then not needed |
| `--out FILE` | `<video>_last_word.md` | report path |

## What it misses

- Speech models guess. If only the very tail of a syllable is clipped, the model may still write the whole word and the line passes. Listen to the endings you care about.
- We measured this on one 29-line Korean narration. With the last 0.5 seconds of sound removed from every line, all 29 lines were flagged. With the last 0.25 seconds removed, 20 of 29 were flagged and 9 passed.
- The JSON output has `last_word_probability`. The 9 clipped lines that passed scored 0.34 to 0.75, and most intact lines scored above 0.8. Two intact lines scored 0.65 and 0.76 because the model misheard them, so the tool reports the number but does not judge by it. A low score is a good reason to listen.
- It also goes the other way: a correct line can be flagged because the model misheard it. In three finished Korean videos (89 lines), 3 intact lines were flagged this way, all ending in a made-up slang word. Read the `heard` column, then listen.
- Some questions end with falling pitch on purpose, for example many English questions that start with "what" or "where". Use `--no-questions` if that is most of your script.
- Caption times have to match the sound. A caption that starts late or ends early looks like a cut line.

## Tests

```
python tests/test_last_word_check.py
```

We ran the tests and one full video from a fresh install on Windows 11 with Python 3.12, and with `--no-questions` on Python 3.14. macOS and Linux are untested.

[MIT license](LICENSE)
