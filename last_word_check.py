#!/usr/bin/env python3
"""Check that every line in a finished video is spoken to its last word.

    python last_word_check.py video.mp4                      # uses video.srt
    python last_word_check.py video.mp4 --script script.txt  # one script line per caption, keeps "?" and numbers

Each caption window is transcribed on its own, without showing the script to the speech model.
Exit code: 0 all lines fine, 1 something to listen to, 2 the check could not run.
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

SR = 16000
BEFORE, AFTER = 0.05, 0.25   # seconds added around a caption window
PITCH_WIN = 0.3              # seconds of voice judged at the end of a question
LAST_SYLLABLE_MAX = 0.5      # seconds; longer sounds dragged out

# ---------- text ----------
_CJK = "가-힣ぁ-ゖァ-ヺー一-鿿"


def norm(s):
    """Keep Hangul, kana, Han and digits. Katakana becomes hiragana."""
    s = re.sub(rf"[^{_CJK}0-9]", "", s)
    return "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in s)


def is_latin(s):
    return not re.search(f"[{_CJK}]", s) and re.search(r"[^\W\d_]", s) is not None


def words(s):
    return re.findall(r"[^\W_]+(?:'[^\W_]+)*", s.lower().replace("’", "'"))


_K_TENS = {"열": 10, "스물": 20, "스무": 20, "서른": 30, "마흔": 40, "쉰": 50, "예순": 60, "일흔": 70, "여든": 80, "아흔": 90}
_K_ONES = {"하나": 1, "한": 1, "둘": 2, "두": 2, "셋": 3, "세": 3, "석": 3, "넷": 4, "네": 4, "다섯": 5, "여섯": 6,
           "일곱": 7, "여덟": 8, "아홉": 9}
_SINO = dict(zip("일이삼사오육칠팔구", range(1, 10)))
_T, _O = ("|".join(sorted(d, key=len, reverse=True)) for d in (_K_TENS, _K_ONES))
_K_NUM = re.compile(rf"(?<![가-힣])(?:(?:{_T})(?:{_O})?|(?:{_O})|[일이삼사오육칠팔구십백천만]+)")
_K_SEQ = re.compile(r"(?<![가-힣])[공영일이삼사오육칠팔구]{2,}")


def _korean_value(w):
    for t in sorted(_K_TENS, key=len, reverse=True):
        if w.startswith(t):
            rest = w[len(t):]
            return _K_TENS[t] + _K_ONES.get(rest, 0) if not rest or rest in _K_ONES else None
    if w in _K_ONES:
        return _K_ONES[w]
    total = cur = 0
    for c in w:
        if c in _SINO:
            if cur:
                return None
            cur = _SINO[c]
        elif c in "십백천":
            total, cur = total + (cur or 1) * {"십": 10, "백": 100, "천": 1000}[c], 0
        else:
            total, cur = (total + cur or 1) * 10000, 0
    return total + cur


def korean_numbers(a, b):
    """Turn spelled-out numbers in a into digits, only where b holds the same digits."""
    digits = set(re.findall(r"\d+", b))
    if not digits:
        return a

    def seq(m):
        s = "".join("0" if c in "공영" else str(_SINO[c]) for c in m[0])
        return s if s in digits else m[0]

    def num(m):
        v = _korean_value(m[0])
        return str(v) if str(v) in digits else m[0]
    return _K_NUM.sub(num, _K_SEQ.sub(seq, a))


_E_ONES = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
                                      "fifteen sixteen seventeen eighteen nineteen".split())}
_E_TENS = {w: i * 10 for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}


def english_numbers(ws):
    """['twenty', 'five'] -> ['25']"""
    out, i = [], 0
    while i < len(ws):
        w = ws[i]
        if w in _E_TENS:
            nxt = _E_ONES.get(ws[i + 1]) if i + 1 < len(ws) else None
            if nxt and nxt < 10:
                out.append(str(_E_TENS[w] + nxt))
                i += 2
                continue
            out.append(str(_E_TENS[w]))
        else:
            out.append(str(_E_ONES[w]) if w in _E_ONES else w)
        i += 1
    return out


def ending(line):
    """The part of the line that must be heard: last word (alphabetic scripts) or last two characters."""
    if is_latin(line):
        return words(line)[-1]
    return norm(line)[-2:]


def end_ok(line, heard):
    """One word or two characters of the next line may follow the ending."""
    if is_latin(line):
        want, got = english_numbers(words(line)), english_numbers(words(heard))
        return want[-1] in got[-2:]
    want = norm(korean_numbers(line, heard)).rstrip("っー")
    got = norm(korean_numbers(heard, line)).rstrip("っー")
    tail = want[-2:]
    return bool(tail) and tail in got[-(len(tail) + 2):]


# ---------- files ----------
class CannotRun(Exception):
    pass


def read_srt(path):
    def sec(t):
        h, m, s = t.strip().replace(",", ".").split(":")
        return int(h) * 3600 + int(m) * 60 + float(s)
    cues = []
    text = Path(path).read_text(encoding="utf-8-sig").replace("\r\n", "\n")
    for block in re.split(r"\n\s*\n", text.strip()):
        rows = block.split("\n")
        at = next((i for i, r in enumerate(rows) if "-->" in r), None)
        if at is None:
            continue
        a, b = rows[at].split("-->")
        line = re.sub(r"<[^>]+>|\{[^}]+\}", "", " ".join(rows[at + 1:])).strip()
        cues.append({"start": sec(a), "end": sec(b.split()[0]), "line": line})
    if not cues:
        raise CannotRun(f"no captions found in {path}")
    return cues


def use_script(cues, path):
    lines = [x.strip() for x in Path(path).read_text(encoding="utf-8-sig").splitlines() if x.strip()]
    if len(lines) != len(cues):
        raise CannotRun(f"{len(cues)} captions but {len(lines)} script lines. Give one script line per caption")
    return [{**c, "line": x} for c, x in zip(cues, lines)]


def read_audio(path):
    import numpy as np
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-af", "aresample=async=1:first_pts=0",
                        "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"], capture_output=True)
    if r.returncode or not r.stdout:
        raise CannotRun(f"ffmpeg could not read sound from {path}: {r.stderr.decode('utf-8', 'replace').strip()[:300]}")
    return np.frombuffer(r.stdout, np.float32)


# ---------- questions ----------
def question_word(line, ws):
    """The heard word that ends the last question in the line, or None."""
    marks = list(re.finditer(r"[?？]", line))
    if not marks or not ws:
        return None
    asked = line[:marks[-1].start()]
    size = (lambda s: len("".join(words(s)))) if is_latin(line) else (lambda s: len(norm(s)))
    need, seen = size(asked), 0
    for w in ws:
        seen += size(w[0])
        if seen >= need - 1 and size(w[0]):
            return w
    return ws[-1]


def question_pitch(x, t_end):
    """(semitones per second over the last voiced PITCH_WIN, time the voice stops). None where it cannot be measured."""
    import numpy as np
    import pyworld
    a, b = max(0, int((t_end - PITCH_WIN - 0.35) * SR)), min(len(x), int((t_end + 1.2) * SR))
    if b - a < SR // 10:
        return None, None
    f0, t = pyworld.harvest(np.ascontiguousarray(x[a:b], dtype=np.float64), SR, f0_floor=70, f0_ceil=600, frame_period=5)
    t = t + a / SR
    voiced = np.where((f0 > 0) & (t >= t_end - 0.1))[0]
    if not len(voiced):
        return None, None
    last = voiced[0]
    for k in voiced[1:]:
        if t[k] - t[last] > 0.04 + 1e-9:
            break
        last = k
    stop = float(t[last])
    keep = np.where((f0 > 0) & (t >= stop - PITCH_WIN) & (t <= stop))[0]
    if len(keep) < 5:
        return None, stop
    return float(np.polyfit(t[keep], 12 * np.log2(f0[keep] / f0[keep][0]), 1)[0]), stop


def judge_question(slope, last_syllable):
    why = []
    if slope is None:
        why.append("pitch not measurable")
    elif slope <= 0:
        why.append(f"does not rise ({slope:+.1f} semitones/s)")
    if last_syllable is not None and last_syllable > LAST_SYLLABLE_MAX:
        why.append(f"last syllable drags ({last_syllable:.2f}s)")
    return why


def check_question(line, ws, x):
    w = question_word(line, ws)
    if w is None:
        return ["question not found in the transcript"]
    slope, stop = question_pitch(x, w[2])
    last = None
    if not is_latin(line):   # one character is one syllable only in these scripts
        n = sum(len(norm(v[0])) for v in ws)
        average = (ws[-1][2] - ws[0][1]) / n if n else 0.2
        last = max(stop or 0, w[2]) - w[1] - max(0, len(norm(w[0])) - 1) * average
    return judge_question(slope, last)


# ---------- run ----------
def check(cues, x, listen, questions=True):
    """listen(samples) -> (text, [(word, start, end, probability)])"""
    rows = []
    for i, c in enumerate(cues, 1):
        row = {"n": i, "start": c["start"], "end": c["end"], "line": c["line"], "heard": "", "status": "skipped", "why": []}
        rows.append(row)
        if not (norm(c["line"]) or is_latin(c["line"])):
            row["why"] = ["no words to check"]
            continue
        part = x[int(max(0, c["start"] - BEFORE) * SR):int((c["end"] + AFTER) * SR)]
        if len(part) < SR // 10:
            row.update(status="missing", why=["the video has no sound here"])
            continue
        row["heard"], ws = listen(part)
        row["last_word_probability"] = ws[-1][3] if ws else None
        if not end_ok(c["line"], row["heard"]):
            row.update(status="missing", why=[f"ending \"{ending(c['line'])}\" not heard"])
        elif questions and re.search(r"[?？]", c["line"]):
            row["why"] = check_question(c["line"], ws, part)
            row["status"] = "question" if row["why"] else "ok"
        else:
            row["status"] = "ok"
    return rows


def report(video, rows):
    def cell(s):
        return s.replace("|", "\\|").replace("\n", " ")

    def clock(t):
        return f"{int(t // 60)}:{t % 60:05.2f}"
    out = [f"# Last word check: {Path(video).name}", "", "| # | time | script | heard | result |", "|---|---|---|---|---|"]
    for r in rows:
        out.append(f"| {r['n']} | {clock(r['start'])} | {cell(r['line'])} | {cell(r['heard'])} | "
                   f"{r['status']}{': ' + cell('; '.join(r['why'])) if r['why'] else ''} |")
    return "\n".join(out) + "\n"


def whisper(model, lang):
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        raise CannotRun("faster-whisper is not installed. Run: pip install -r requirements.txt")
    m = WhisperModel(model, device="cpu", compute_type="int8")

    def listen(part):
        # temperature 0 keeps two runs on the same file identical
        segs = list(m.transcribe(part, language=lang, beam_size=5, temperature=0.0,
                                 condition_on_previous_text=False, word_timestamps=True)[0])
        return "".join(s.text for s in segs).strip(), [(w.word, w.start, w.end, round(w.probability, 3)) for s in segs for w in (s.words or [])]
    return listen


def main(argv=None):
    p = argparse.ArgumentParser(description="Check that every line in a finished video is spoken to its last word.")
    p.add_argument("video")
    p.add_argument("--srt", help="captions with the script text (default: same name as the video)")
    p.add_argument("--script", help="text file with one script line per caption, when the captions dropped punctuation")
    p.add_argument("--lang", default="ko", help="spoken language code for the speech model (default: ko)")
    p.add_argument("--model", default="small", help="faster-whisper model (default: small)")
    p.add_argument("--no-questions", action="store_true", help="skip the rising pitch check on lines with '?'")
    p.add_argument("--out", help="report path (default: <video>_last_word.md, plus .json)")
    a = p.parse_args(argv)
    try:
        video = Path(a.video)
        srt = Path(a.srt) if a.srt else video.with_suffix(".srt")
        for f in (video, srt, *([Path(a.script)] if a.script else [])):
            if not f.is_file():
                raise CannotRun(f"file not found: {f}")
        cues = read_srt(srt)
        if a.script:
            cues = use_script(cues, a.script)
        questions = not a.no_questions and any(re.search(r"[?？]", c["line"]) for c in cues)
        if questions:
            try:
                import pyworld  # noqa: F401
            except ImportError:
                raise CannotRun("pyworld is not installed, needed for lines with '?'. Install it or add --no-questions")
        rows = check(cues, read_audio(video), whisper(a.model, a.lang), questions)
    except (CannotRun, OSError, ValueError) as e:
        print(f"could not run: {e}", file=sys.stderr)
        return 2
    out = Path(a.out) if a.out else video.with_name(video.stem + "_last_word.md")
    out.write_text(report(video, rows), encoding="utf-8")
    out.with_suffix(".json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    bad = [r for r in rows if r["status"] in ("missing", "question")]
    for r in bad:
        print(f"line {r['n']} at {r['start']:.2f}s: {'; '.join(r['why'])}\n  script: {r['line']}\n  heard:  {r['heard']}")
    skipped = sum(r["status"] == "skipped" for r in rows)
    print(f"{len(rows)} lines, {len(bad)} to listen to, {skipped} skipped -> {out}")
    return 1 if bad else 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    sys.exit(main())
