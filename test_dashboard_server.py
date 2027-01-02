import http.client
import json
from pathlib import Path
import tempfile
import threading
import unittest
import dashboard_server as ds

def capture(root, name, manifest=None, report=None, reviewed=None, **info):
    folder=Path(root)/name; folder.mkdir()
    (folder/"capture.json").write_text(json.dumps({"captured_at":"2027-01-01T18:11:17-08:00","detected_outcome":"defeat",
        "stop_reason":"defeat","source_file":"C:\\Users\\someone\\Videos\\x.mkv","duration_seconds":718.7,**info}),encoding="utf-8")
    if manifest is not None: (folder/"manifest.json").write_text(json.dumps(manifest),encoding="utf-8")
    if reviewed is not None: (folder/"match-stats.json").write_text(json.dumps(reviewed),encoding="utf-8")
    if report is not None: (folder/"coaching-report.md").write_text(report,encoding="utf-8")

class TestMatches(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup); self.root=Path(tmp.name)
    def one(self): return ds.load_matches(self.root)[0]

    def test_match_follows_contract(self):
        capture(self.root,"m1",{"hero":"Mercy","rank":"Gold"},"# Report é")
        self.assertEqual(ds.load_matches(self.root),[{"id":"m1","date":"2027-01-01T18:11:17-08:00","hero":"Mercy",
            "rank":"Gold","map":None,"result":"loss","durationSeconds":718.7,"complete":None,"report":"# Report é",
            "stats":dict.fromkeys(("eliminations","assists","deaths","damage","healing","mitigation"))}])

    def test_results(self):
        for outcome,result in (("victory","win"),("defeat","loss"),("draw","draw"),("unknown","unknown"),(None,"unknown"),([],"unknown")):
            with self.subTest(outcome=outcome): self.assertEqual(ds.result_of(outcome),result)

    def test_interrupted_capture_is_incomplete(self):
        capture(self.root,"m1",stop_reason="monitor stopped",detected_outcome="unknown")
        self.assertIs(self.one()["complete"],False)

    def test_blank_or_missing_details_are_null(self):
        capture(self.root,"m1",{"hero":" ","rank":""})
        capture(self.root,"m2")
        for m in ds.load_matches(self.root): self.assertEqual((m["hero"],m["rank"],m["report"]),(None,None,None))

    def test_invalid_date_and_duration_are_null(self):
        for i,(date,seconds) in enumerate((("soon",-1),(None,"x"),(5,float("nan")),("",True))):
            capture(self.root,f"m{i}",captured_at=date,duration_seconds=seconds)
        for m in ds.load_matches(self.root): self.assertEqual((m["date"],m["durationSeconds"]),(None,None))

    def test_unreadable_match_does_not_hide_others(self):
        capture(self.root,"good")
        for name,text in (("bad","{"),("list","[]")):
            (self.root/name).mkdir(); (self.root/name/"capture.json").write_text(text)
        (self.root/"still-encoding").mkdir()
        self.assertEqual([m["id"] for m in ds.load_matches(self.root)],["good"])

    def test_reviewed_stats_fill_gaps(self):
        stats={"eliminations":20,"assists":0,"deaths":7,"damage":15000.5,"healing":None,"mitigation":12000}
        capture(self.root,"m1",{"hero":"Mercy"},reviewed={"schemaVersion":1,"hero":"Mixed","map":"Nepal","complete":True,"stats":stats})
        m=self.one()
        self.assertEqual((m["hero"],m["map"],m["complete"],m["stats"]),("Mixed","Nepal",True,stats))

    def test_invalid_reviewed_values_are_null(self):
        capture(self.root,"m1",{"hero":"Mercy"},reviewed={"schemaVersion":1,"hero":None,"map":7,"complete":"yes",
            "stats":{"eliminations":-1,"assists":"3","deaths":True,"extra":5}})
        m=self.one()
        self.assertEqual((m["hero"],m["map"],m["complete"],m["stats"]),("Mercy",None,None,dict.fromkeys(ds.STATS)))

    def test_extreme_numeric_values_do_not_hide_valid_matches(self):
        capture(self.root,"bad",duration_seconds=10**400,reviewed={"schemaVersion":1,"stats":{"deaths":10**400,"assists":0}})
        capture(self.root,"good")
        matches={m["id"]:m for m in ds.load_matches(self.root)}
        self.assertEqual(set(matches),{"bad","good"})
        self.assertIsNone(matches["bad"]["durationSeconds"])
        self.assertIsNone(matches["bad"]["stats"]["deaths"])
        self.assertEqual(matches["bad"]["stats"]["assists"],0)

    def test_schema_version_must_be_integer_one(self):
        for i,version in enumerate((True,1.0,"1",None)):
            capture(self.root,str(i),reviewed={"schemaVersion":version,"map":"Nepal","stats":{"deaths":4}})
        for m in ds.load_matches(self.root):
            self.assertIsNone(m["map"])
            self.assertIsNone(m["stats"]["deaths"])

    def test_unusable_reviewed_file_is_ignored(self):
        for i,reviewed in enumerate((["x"],{"schemaVersion":2,"map":"Nepal"},{"schemaVersion":1,"map":None,"stats":[]})):
            capture(self.root,f"m{i}",reviewed=reviewed)
        for m in ds.load_matches(self.root): self.assertEqual((m["map"],m["stats"]),(None,dict.fromkeys(ds.STATS)))

    def test_review_cannot_mark_interrupted_capture_complete(self):
        capture(self.root,"m1",detected_outcome="unknown",reviewed={"schemaVersion":1,"complete":True})
        self.assertIs(self.one()["complete"],False)

    def test_newest_first_and_missing_folder(self):
        capture(self.root,"20270101-1"); capture(self.root,"20270102-1")
        self.assertEqual([m["id"] for m in ds.load_matches(self.root)],["20270102-1","20270101-1"])
        self.assertEqual(ds.load_matches(self.root/"missing"),[])

class TestServer(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup); self.root=Path(tmp.name); capture(self.root,"m1")
        self.server=ds.make_server(lambda:self.root,0); self.port=self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever,daemon=True).start()
        self.addCleanup(self.server.server_close); self.addCleanup(self.server.shutdown)
    def get(self,path,host=None,method="GET"):
        c=http.client.HTTPConnection("127.0.0.1",self.port,timeout=5); self.addCleanup(c.close)
        c.request(method,path,headers={"Host":host} if host else {}); r=c.getresponse(); return r,r.read()

    def test_only_this_computer_can_connect(self):
        self.assertEqual(self.server.server_address[0],"127.0.0.1")

    def test_page_and_matches(self):
        r,body=self.get("/"); self.assertEqual(r.status,200); self.assertIn(b"<html",body.lower())
        self.assertIn("connect-src 'self'",r.getheader("Content-Security-Policy"))
        r,body=self.get("/api/matches"); self.assertEqual(json.loads(body)["matches"][0]["id"],"m1")
        self.assertEqual(r.getheader("Cache-Control"),"no-store")

    def test_private_paths_are_not_exposed(self):
        _,body=self.get("/api/matches"); self.assertNotIn(b"someone",body); self.assertNotIn(b"mkv",body)

    def test_new_matches_appear_without_restart(self):
        capture(self.root,"m2"); self.assertEqual(len(json.loads(self.get("/api/matches")[1])["matches"]),2)

    def test_nothing_else_is_served(self):
        for path in ("/../auto_coach.py","/m1/capture.json","/smoke-test.cjs","/%2e%2e/auto_coach.py"):
            with self.subTest(path=path): self.assertEqual(self.get(path)[0].status,404)
        self.assertEqual(self.get("/api/matches",method="POST")[0].status,501)

    def test_other_websites_cannot_read_matches(self):
        for host in ("evil.example",f"evil.example:{self.port}"):
            with self.subTest(host=host): self.assertEqual(self.get("/api/matches",host)[0].status,403)
        self.assertEqual(self.get("/api/matches",f"localhost:{self.port}")[0].status,200)

    def test_running_dashboard_is_recognised(self):
        self.assertTrue(ds.already_running(self.port))
        self.server.shutdown(); self.server.server_close()
        self.assertFalse(ds.already_running(self.port))

if __name__=="__main__": unittest.main()
