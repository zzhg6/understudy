import importlib.machinery, os, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ["UNDERSTUDY_HOME"] = tempfile.mkdtemp()
sp = importlib.machinery.SourceFileLoader("sp", os.path.join(ROOT, "bin", "understudy")).load_module()

FULL = {"gemini": {"5h": {"left": 0.9}, "weekly": {"left": 0.9}}, "3p": {"5h": {"left": 1.0}, "weekly": {"left": 1.0}}}


class Tiers(unittest.TestCase):
    def test_boundaries(self):
        self.assertEqual([sp.tier(x) for x in (None, 0, 29.9, 30, 49, 50, 74, 75, 100)], [0, 0, 0, 1, 1, 2, 2, 3, 3])


class Pools(unittest.TestCase):
    def test_prefers_gemini(self):
        self.assertEqual(sp.choose_pool(FULL, "code"), "gemini")

    def test_falls_back_to_3p_when_gemini_5h_low(self):
        a = dict(FULL, gemini={"5h": {"left": 0.1}, "weekly": {"left": 0.9}})
        self.assertEqual(sp.choose_pool(a, "code"), "3p")

    def test_media_has_no_3p_model(self):
        a = dict(FULL, gemini={"5h": {"left": 0.1}, "weekly": {"left": 0.9}})
        self.assertIsNone(sp.choose_pool(a, "media"))

    def test_weekly_floor(self):
        a = {"gemini": {"5h": {"left": 0.9}, "weekly": {"left": 0.01}}}
        self.assertIsNone(sp.choose_pool(a))


class Parsing(unittest.TestCase):
    def test_claude_bucket_format(self):
        r = sp.parse_claude({"five_hour": {"utilization": 42.4, "resets_at": "2026-12-22T01:50:00Z"}, "seven_day": {"utilization": 10}})
        self.assertEqual(r["5h"]["used"], 42.4)
        self.assertEqual(r["weekly"]["used"], 10.0)

    def test_claude_limits_format(self):
        r = sp.parse_claude({"limits": [{"kind": "session", "percent": 61, "resets_at": 1797900000}]})
        self.assertEqual(r["5h"]["used"], 61.0)
        self.assertTrue(r["5h"]["resets"].endswith("Z"))

    def test_agy_buckets(self):
        r = sp.parse_agy_buckets([("Gemini Models", "5h", 0.8, "t"), ("Gemini Models", "weekly", 0.9, "t"),
                                  ("Claude and GPT models", "5h", 1, None)])
        self.assertEqual(r["gemini"]["5h"]["left"], 0.8)
        self.assertEqual(r["3p"]["5h"]["left"], 1.0)


class Route(unittest.TestCase):
    def test_line_names_model(self):
        line = sp.route_line({"claude": {"5h": {"used": 80}}, "agy": FULL}, "bulk")
        self.assertIn("tier=3", line)
        self.assertIn(sp.DEFAULT_ROUTING["gemini"]["bulk"], line)

    def test_keep_when_agy_low(self):
        line = sp.route_line({"claude": {"5h": {"used": 80}}, "agy": {"gemini": {"5h": {"left": 0.0}, "weekly": {"left": 0.0}}}})
        self.assertIn("KEEP", line)


class SizeGate(unittest.TestCase):
    def _run(self, used):
        import io, contextlib
        os.environ["UNDERSTUDY_CLAUDE_5H"] = str(used)
        real, sp.usage = sp.usage, lambda fresh=False, only=None: (
            real(only=only) if only == ("claude",) else {"agy": {}})  # agy empty -> quota gate, never runs agy
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                rc = sp.run("code", "x", tempfile.mkdtemp(), size="S")
        finally:
            sp.usage = real
            del os.environ["UNDERSTUDY_CLAUDE_5H"]
        return rc, out.getvalue()

    def test_s_refused_below_75(self):
        rc, out = self._run(60)
        self.assertEqual(rc, 3)
        self.assertIsNone((sp.load(sp.path("cache.json"), {}) or {}).get("claude"))  # override not persisted
        self.assertIn("size gate", out)

    def test_s_allowed_above_75(self):
        rc, out = self._run(80)
        self.assertNotIn("size gate", out)


class Eval(unittest.TestCase):
    def test_grader_scores_reference(self):
        d = tempfile.mkdtemp()
        with open(os.path.join(d, "durations.py"), "w") as f:
            f.write(
                "import re\n"
                "U={'w':604800,'d':86400,'h':3600,'m':60,'s':1}\n"
                "def parse_duration(s):\n"
                "    if not isinstance(s,str) or not s.strip(): raise ValueError(s)\n"
                "    m=re.fullmatch(r'\\s*(?:(\\d+)w)?\\s*(?:(\\d+)d)?\\s*(?:(\\d+)h)?\\s*(?:(\\d+)m)?\\s*(?:(\\d+)s)?\\s*',s)\n"
                "    if not m or not any(m.groups()): raise ValueError(s)\n"
                "    return sum(int(v)*U[k] for k,v in zip('wdhms',m.groups()) if v)\n")
        self.assertEqual(sp.grade(d), 1.0)

    def test_base_strips_effort(self):
        self.assertEqual(sp.base("gemini-4-neon-xhigh"), "gemini-4-neon")
        self.assertEqual(sp.base("gemini-pro-orchestrator-neon"), "gemini-pro-orchestrator-neon")


if __name__ == "__main__":
    unittest.main()
