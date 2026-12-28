import contextlib, io, sys, tempfile, unittest
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import last_word_check as L


class Endings(unittest.TestCase):
    def test_table(self):
        for line, heard, ok in [
            ("미안하다고 했다.", "미안하다고 했다", True),
            ("필요 없다고 했다", "필요 없다고 했", False),        # cut inside the last word
            ("미안하다고 했다", "미안하다고 했다 그런", True),     # next line leaks in
            ("미안하다고 했다", "미안하다고 했다 그런데 말이야", False),
            ("우리 애는 세 살", "우리 애는 3살", True),
            ("우리 애는 세 살", "우리 애는 4살", False),
            ("번호는 공삼칠", "번호는 037", True),
            ("서른다섯", "35", True),
            ("ください！", "クダサイ", True),
            ("Not that jumper.", "not that jumper", True),
            ("Not that jumper.", "not that jump", False),
            ("She is twenty-five.", "She is 25", True),
            ("I don’t", "I don't", True),
            ("C'est déjà l'été.", "c'est déjà l'été", True),
            ("끝까지 말했다", "", False),
        ]:
            with self.subTest(line=line, heard=heard):
                self.assertEqual(L.end_ok(line, heard), ok)


class Files(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.addCleanup(self.d.cleanup)
        self.p = Path(self.d.name)

    def test_srt(self):
        f = self.p / "a.srt"
        f.write_bytes("\ufeff1\r\n00:00:01,500 --> 00:00:02,000\r\n<i>두 줄</i>\r\n자막\r\n\r\n2\r\n01:00:00.000 --> 01:00:01.000\r\nb\r\n".encode())
        c = L.read_srt(f)
        self.assertEqual([(x["start"], x["end"], x["line"]) for x in c], [(1.5, 2.0, "두 줄 자막"), (3600.0, 3601.0, "b")])

    def test_script_count_must_match(self):
        f = self.p / "s.txt"
        f.write_text("한 줄", encoding="utf-8")
        with self.assertRaises(L.CannotRun):
            L.use_script([{"line": "a"}, {"line": "b"}], f)

    def test_cannot_run_is_2(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(L.main([str(self.p / "none.mp4")]), 2)


def tone(f0, f1, sec=1.0):
    t = np.arange(int(sec * L.SR)) / L.SR
    f = f0 + (f1 - f0) * t / sec
    ph = 2 * np.pi * np.cumsum(f) / L.SR
    return sum(np.sin(ph * k) / k for k in range(1, 6)).astype(np.float32) * 0.2


class Questions(unittest.TestCase):
    def setUp(self):
        try:
            import pyworld  # noqa: F401
        except ImportError:
            self.skipTest("pyworld not installed")

    def test_rise_and_fall(self):
        quiet = np.zeros(L.SR // 2, np.float32)
        up, _ = L.question_pitch(np.concatenate([tone(150, 260), quiet]), 0.95)
        down, stop = L.question_pitch(np.concatenate([tone(260, 150), quiet]), 0.95)
        self.assertGreater(up, 0)
        self.assertLess(down, 0)
        self.assertAlmostEqual(stop, 1.0, delta=0.08)
        self.assertEqual(L.judge_question(up, 0.2), [])
        self.assertEqual(len(L.judge_question(down, 0.8)), 2)
        self.assertEqual(len(L.judge_question(None, None)), 1)


class Run(unittest.TestCase):
    def test_statuses(self):
        cues = [{"start": i, "end": i + 1, "line": s} for i, s in enumerate(["끝까지 말했다", "끝까지 말했다", "♪", "소리 없음"])]
        heard = iter([("끝까지 말했다", []), ("끝까지 말했", [])])
        rows = L.check(cues, np.zeros(int(2.9 * L.SR), np.float32), lambda p: next(heard))
        self.assertEqual([r["status"] for r in rows], ["ok", "missing", "skipped", "missing"])
        self.assertIn("a \\| b", L.report("v.mp4", [{**rows[0], "line": "a | b"}]))


if __name__ == "__main__":
    unittest.main()
