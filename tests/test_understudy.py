import contextlib, importlib.machinery, io, json, os, subprocess, sys, tempfile, time, unittest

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


FAKE_AGY = """#!/usr/bin/env python3
import json, os, sys, time
if sys.argv[1] == "usage":
    quota = os.environ.get("FAKE_LEFT_FILE")
    left = json.loads(open(quota).read() if quota else os.environ["FAKE_LEFT"])
    print(json.dumps({"command": {"data": {"groups": [
        {"name": n, "buckets": [{"window": w, "remaining_fraction": f} for w in ("5h", "weekly")]} for n, f in left.items()]}}}))
else:
    if os.environ.get("FAKE_PROMPT_FILE"):
        with open(os.environ["FAKE_PROMPT_FILE"], "w") as f:
            f.write(sys.argv[sys.argv.index("-p") + 1])
    time.sleep(float(os.environ.get("FAKE_SECS", "0")))
    print(json.dumps({"status": "SUCCESS", "response": os.environ.get("FAKE_ANSWER", "done"), "usage": {"total_tokens": 100}}))
"""


class Run(unittest.TestCase):
    """The real program in its own process, with a stand-in for agy. No network, no Keychain."""
    def setUp(self):
        self.home, self.dir, bin_ = tempfile.mkdtemp(), tempfile.mkdtemp(), tempfile.mkdtemp()
        with open(os.path.join(bin_, "agy"), "w") as f:
            f.write(FAKE_AGY)
        os.chmod(f.name, 0o755)
        self.env = dict(os.environ, UNDERSTUDY_HOME=self.home, UNDERSTUDY_OFFICIAL="1", UNDERSTUDY_POLL="0.3", PATH=bin_ + ":" + os.environ["PATH"],
                        FAKE_LEFT=json.dumps({"Gemini Models": 0.9, "Claude and GPT models": 0.9}))

    def start(self, kind, *opts, **env):
        return subprocess.Popen([sys.executable, os.path.join(ROOT, "bin", "understudy"), "run", kind, "--dir", self.dir, *opts, "x"],
                                env=dict(self.env, **env), stdout=subprocess.PIPE, text=True)

    def finish(self, p):
        out = p.communicate(timeout=60)[0]
        return p.returncode, json.loads(out)

    def test_noop_check_is_not_reported_as_a_check(self):
        for noop in ("true", " : ", "exit 0", "/usr/bin/true"):
            rc, r = self.finish(self.start("review", "--check", noop))
            self.assertEqual((rc, r["ok"], r["check"]), (0, True, None), noop)

    def test_real_check_still_decides(self):
        rc, r = self.finish(self.start("code", "--check", "true && exit 7"))
        self.assertEqual((rc, r["check"]["exit"]), (1, 7))

    def test_run_without_an_answer_is_not_ok(self):
        rc, r = self.finish(self.start("review", FAKE_ANSWER=" "))
        self.assertEqual((rc, r["ok"]), (1, False))

    def test_named_model_is_measured_on_its_own_pool(self):
        self.assertEqual(self.finish(self.start("code", "--model", "gemini-helium-high"))[1]["pool"], "gemini")
        self.assertEqual(self.finish(self.start("code", "--model", "claude-opus-5-5-high"))[1]["pool"], "3p")

    def test_says_how_many_runs_shared_the_quota_reading(self):
        long, short = self.start("code", FAKE_SECS="3"), self.start("code", FAKE_SECS="1.5")
        other_pool = self.start("code", "--model", "claude-opus-5-5-high", FAKE_SECS="1.5")
        got = [self.finish(p)[1]["quota_shared_with"] for p in (short, long, other_pool)]
        self.assertEqual(got, [1, 1, 0])  # short ends while long still runs; long sees short in the log
        self.assertEqual(self.finish(self.start("code"))[1]["quota_shared_with"], 0)

    def wait_until_running(self, p):
        for _ in range(200):
            if os.path.exists(os.path.join(self.home, "active", str(p.pid))):
                return
            time.sleep(0.05)
        self.fail("run did not start")

    def left(self, gemini, other=0.9):
        self.env["FAKE_LEFT"] = json.dumps({"Gemini Models": gemini, "Claude and GPT models": other})

    def test_run_waits_its_turn_when_another_holds_the_quota(self):
        self.left(0.35)  # a run without history reserves 10%, and 20% must stay
        first = self.start("code", FAKE_SECS="3")
        self.wait_until_running(first)
        rc, r = self.finish(self.start("code"))
        self.assertEqual((rc, r["ok"]), (3, False))
        self.assertIn("reserved", r["error"])
        self.assertEqual(self.finish(self.start("code", "--model", "claude-opus-5-5-high"))[0], 0)  # other pool is free
        self.assertEqual(self.finish(first)[0], 0)
        self.assertEqual(self.finish(self.start("code"))[0], 0)

    def test_simultaneous_starts_cannot_overbook(self):
        self.left(0.45)
        codes = [self.finish(p)[0] for p in [self.start("code", FAKE_SECS="4") for _ in range(6)]]
        self.assertEqual(sorted(codes), [0, 0, 3, 3, 3, 3])

    def test_named_model_cannot_skip_the_quota_gate(self):
        self.left(0.1)
        self.assertEqual(self.finish(self.start("code", "--model", "gemini-helium-high"))[0], 3)

    def test_named_model_still_runs_when_quota_is_unreadable(self):
        self.env["FAKE_LEFT"] = "{}"
        self.assertEqual(self.finish(self.start("code", "--model", "gemini-helium-high"))[0], 0)

    def test_killed_run_holds_nothing(self):
        self.left(0.35)
        p = self.start("code", FAKE_SECS="5")
        self.wait_until_running(p)
        p.kill()
        p.communicate()
        self.assertEqual(self.finish(self.start("code"))[1]["quota_shared_with"], 0)

    def test_wait_starts_when_the_other_run_is_done(self):
        self.left(0.35)
        first = self.start("code", FAKE_SECS="2")
        self.wait_until_running(first)
        second = self.start("code", "--wait", "1")
        self.assertEqual([self.finish(p)[0] for p in (first, second)], [0, 0])
        with open(os.path.join(self.home, "log.jsonl")) as f:
            a, b = [json.loads(l)["window"] for l in f]
        self.assertGreaterEqual(b[0], a[1] - 1)  # the time spent waiting is not part of the run

    def test_wait_starts_when_the_quota_is_back(self):
        self.left(0.1)
        quota = self.env["FAKE_LEFT_FILE"] = os.path.join(self.home, "left.json")
        with open(quota, "w") as f:
            f.write(self.env["FAKE_LEFT"])
        p = self.start("code", "--model", "gemini-helium-high", "--wait", "1")
        time.sleep(1.5)
        self.assertIsNone(p.poll())
        with open(quota + ".new", "w") as f:
            json.dump({"Gemini Models": 0.9}, f)
        os.replace(f.name, quota)
        self.assertEqual(self.finish(p)[0], 0)

    def test_wait_gives_up_after_its_time(self):
        self.left(0.1, 0.1)
        began = time.time()
        rc, r = self.finish(self.start("code", "--wait", "0.03"))
        self.assertGreaterEqual(time.time() - began, 1.8)
        self.assertEqual((rc, r["ok"]), (3, False))
        self.assertIn("quota gate", r["error"])

    def test_does_not_wait_for_a_quota_it_cannot_read(self):
        self.env["FAKE_LEFT"] = "{}"
        self.env["PATH"] = "/usr/bin:/bin"
        self.env["HOME"] = self.home  # no agy anywhere
        p = self.start("code", "--wait", "1")
        self.addCleanup(p.kill)
        self.assertEqual(p.wait(timeout=15), 3)
        p.stdout.close()

    def test_waiting_run_takes_whichever_pool_recovers(self):
        self.left(0.1, 0.1)
        quota = self.env["FAKE_LEFT_FILE"] = os.path.join(self.home, "left.json")
        with open(quota, "w") as f:
            f.write(self.env["FAKE_LEFT"])
        p = self.start("code", "--wait", "1")
        time.sleep(1.5)
        self.assertIsNone(p.poll())
        with open(quota + ".new", "w") as f:
            json.dump({"Gemini Models": 0.1, "Claude and GPT models": 0.9}, f)
        os.replace(f.name, quota)
        rc, r = self.finish(p)
        self.assertEqual((rc, r["pool"]), (0, "3p"))

    def test_answer_of_a_readonly_run_is_not_cut(self):
        answer = "finding " * 1000
        for kind in ("review", "longctx"):
            self.assertEqual(self.finish(self.start(kind, FAKE_ANSWER=answer))[1]["response"], answer)
        cut = self.finish(self.start("code", FAKE_ANSWER=answer))[1]["response"]
        self.assertLess(len(cut), 2700)
        self.assertIn("[full: ", cut)

    def test_saved_answer_has_no_file_links_either(self):
        rid = self.finish(self.start("review", FAKE_ANSWER="see [a.cpp:7](file:///tmp/w/a.cpp#L7) and [b](https://x.org)"))[1]["id"]
        with open(os.path.join(self.home, "runs", rid + ".json")) as f:
            self.assertEqual(json.load(f)["response"], "see a.cpp:7 and [b](https://x.org)")

    def test_review_is_asked_for_findings_not_for_a_150_word_summary(self):
        asked = self.env["FAKE_PROMPT_FILE"] = os.path.join(self.home, "asked")
        got = {}
        for kind in ("review", "longctx", "code"):
            self.finish(self.start(kind))
            with open(asked) as f:
                got[kind] = f.read()
        self.assertIn("most severe first", got["review"])
        self.assertIn("No findings", got["review"])  # an empty answer would count as a failed run
        self.assertEqual(["150 words" in got[k] for k in ("review", "longctx", "code")], [False, False, True])
        self.assertEqual(["Do NOT modify" in got[k] for k in ("review", "longctx", "code")], [True, True, False])


def row(start, end, tokens, pp, model="gemini-helium-high", pool="gemini"):
    return {"id": "x", "window": [start, end], "secs": end - start, "tokens": tokens, "quota_pp": pp, "model": model, "pool": pool}


class QuotaCost(unittest.TestCase):
    def test_run_alone_pays_the_whole_reading(self):
        a, later = row(0, 100, 500, 4.0), row(100, 200, 500, 4.0)
        self.assertEqual(sp.quota_cost(a, [a, later]), 4.0)

    def test_overlapping_runs_split_the_reading_by_tokens(self):
        a, b = row(0, 100, 100, 8.0), row(0, 100, 300, 8.0)
        self.assertEqual([sp.quota_cost(r, [a, b]) for r in (a, b)], [2.0, 6.0])

    def test_partial_overlap_counts_only_the_shared_part(self):
        a, b = row(0, 100, 100, 6.0), row(50, 150, 400, 9.0)  # half of b's tokens fall inside a: 100 of 300
        self.assertAlmostEqual(sp.quota_cost(a, [a, b]), 2.0)

    def test_other_pool_does_not_share(self):
        a, b = row(0, 100, 100, 6.0), row(0, 100, 900, 50.0, "claude-opus-5-5-high", "3p")
        self.assertEqual(sp.quota_cost(a, [a, b]), 6.0)

    def test_old_reading_from_the_wrong_pool_is_unknown(self):
        a = row(0, 100, 100, 0.0, "gemini-helium-high", "3p")
        self.assertIsNone(sp.quota_cost(a, [a]))

    def test_old_log_lines_get_their_window_from_id_and_secs(self):
        a, b = [{"id": i, "secs": 60, "tokens": 100, "quota_pp": 5.0, "model": "gemini-helium-high", "pool": "gemini"}
                for i in ("20261226-120000", "20261226-120000")]
        self.assertEqual(sp.quota_cost(a, [a, b]), 2.5)

    def guess(self, model, costs, ok=True):
        rows = [dict(row(i * 100, i * 100 + 50, 100, c, model, sp.pool_of(model)), kind="code", ok=ok) for i, c in enumerate(costs)]
        return sp.expected_cost(model, "code", rows)

    def test_expected_cost_without_enough_history_is_a_careful_default(self):
        self.assertEqual(self.guess("gemini-helium-high", []), 10)
        self.assertEqual(self.guess("claude-opus-5-5-high", []), 30)
        self.assertEqual(self.guess("gemini-helium-high", [0.1, 0.2]), 10)
        self.assertEqual(self.guess("gemini-pro-orchestrator-neon", [40.0]), 40.0)

    def test_expected_cost_is_near_the_top_of_past_runs(self):
        self.assertEqual(self.guess("gemini-helium-high", [3.0, 1.0, 2.0, 5.0, 4.0]), 5.0)

    def test_expected_cost_ignores_crashed_runs(self):
        self.assertEqual(self.guess("claude-opus-5-5-high", [5.0, 5.0, 5.0], ok=False), 30)

    def test_status_averages_the_split_cost(self):
        rows = [row(0, 100, 100, 8.0), row(0, 100, 300, 8.0)]
        with open(sp.path("log.jsonl"), "w") as f:
            f.writelines(json.dumps(r) + "\n" for r in rows)
        real, sp.usage = sp.usage, lambda **k: {"agy": FULL}
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                sp.status()
        finally:
            sp.usage = real
            os.remove(sp.path("log.jsonl"))
        self.assertIn("runs=2   avg ~4.00 pp", out.getvalue())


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
