"""Click through the dashboard in a real browser. Optional: pip install playwright (uses installed Edge)."""
import json
from pathlib import Path
import tempfile
import threading
import unittest
import dashboard_server as ds
from test_dashboard_server import capture
try: from playwright.sync_api import sync_playwright
except ImportError: sync_playwright=None

REPORT="# Ramattra report\n\n**Role:** Tank\n\n## Fights\n\n- Observed: `ult` ready\n- <img src=x onerror=\"window.injected=1\">\n\n1. First\n2. Second\n\n| Habit | Target |\n|---|---|\n| **Block** | 5 |\n"

@unittest.skipUnless(sync_playwright,"Playwright required")
class TestDashboard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw=sync_playwright().start(); cls.addClassCleanup(cls.pw.stop)
        cls.browser=cls.pw.chromium.launch(channel="msedge"); cls.addClassCleanup(cls.browser.close)
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup); self.root=Path(tmp.name)
        capture(self.root,"m1",{"hero":"zenyatta"},captured_at="2026-12-30T10:00:00-08:00",detected_outcome="victory")
        capture(self.root,"m2",{"hero":"Zenyatta"},REPORT,captured_at="2026-12-31T10:00:00-08:00")
        capture(self.root,"m3",captured_at="2027-01-01T10:00:00-08:00",detected_outcome="unknown")
        self.server=ds.make_server(lambda:self.root,0); threading.Thread(target=self.server.serve_forever,args=(.02,),daemon=True).start()
        self.addCleanup(self.server.server_close); self.addCleanup(self.server.shutdown)
        context=self.browser.new_context(viewport={"width":1440,"height":900}); self.addCleanup(context.close)
        context.set_default_timeout(4000); self.page=p=context.new_page(); self.errors=[]
        p.on("pageerror",lambda e:self.errors.append(str(e))); p.on("console",lambda m:self.errors.append(m.text) if m.type=="error" else None)
        p.goto(f"http://127.0.0.1:{self.server.server_address[1]}/"); self.connected()
    def connected(self): self.page.get_by_text("Local service connected",exact=True).wait_for()
    def rows(self): return self.page.locator("#match-table tbody tr")
    def row(self,i): return self.rows().nth(i)
    def edit(self,i,**values):
        self.row(i).get_by_role("button",name="Edit").click(); self.fill(**values)
    def fill(self,**values):
        for k,v in values.items():
            f=self.page.locator(f"#match-form [name={k}]")
            f.select_option(v) if k in ("result","complete") else f.fill(v)
        self.page.get_by_role("button",name="Save entry").click()

    def test_no_console_errors(self): self.assertEqual(self.errors,[])

    def test_navigation_matches_page_order_and_marks_current_section(self):
        p=self.page; ids=[a.get_attribute("href")[1:] for a in p.locator(".nav a").all()]
        tops=[p.locator("#"+i).bounding_box()["y"] for i in ids]; self.assertEqual(tops,sorted(tops))
        for i in ids[::-1]:
            p.locator(f'.nav a[href="#{i}"]').click(); self.assertEqual(p.locator('.nav a[aria-current="true"]').get_attribute("href"),"#"+i)

    def test_filters_and_clearing_them(self):
        p=self.page; self.assertEqual(self.rows().count(),3)
        p.locator("#coverage-filter").select_option("complete"); self.assertIn("No matches fit these filters",p.locator("#match-table").inner_text())
        p.get_by_role("button",name="Clear filters").first.click(); self.assertEqual(self.rows().count(),3)
        self.assertEqual(p.locator("#coverage-filter").input_value(),"all")

    def test_hero_names_ignore_capitals(self):
        p=self.page; self.assertEqual(p.locator("#hero-table tbody tr").count(),1); self.assertIn("2",p.locator("#hero-table tbody tr").inner_text())
        self.assertEqual(p.locator("#hero-filter option").all_inner_texts(),["All heroes","Zenyatta"])
        p.locator("#hero-filter").select_option("Zenyatta"); self.assertEqual(self.rows().count(),2)

    def test_report_is_formatted_and_safe(self):
        p=self.page; self.row(1).get_by_role("button",name="Read").click(); r=p.locator("#report-text")
        for tag in ("h3","strong","ul li","ol li","table td","code"): self.assertGreater(r.locator(tag).count(),0,tag)
        for mark in ("**","##","|---|","`"): self.assertNotIn(mark,r.inner_text())
        self.assertIn("<img",r.inner_text()); self.assertIsNone(p.evaluate("window.injected??null"))
        p.keyboard.press("Escape"); self.assertFalse(p.locator("#report-dialog").is_visible())
        self.row(1).get_by_role("button",name="Read").click(); p.mouse.click(5,5); self.assertFalse(p.locator("#report-dialog").is_visible())

    def test_no_button_for_missing_report(self):
        self.assertEqual(self.row(0).locator("[data-report]").count(),0); self.assertIn("None",self.row(0).inner_text())

    def test_add_edit_and_remove_match(self):
        p=self.page; p.locator("#add-match").click(); self.fill(hero="Ana",result="win",deaths="0",eliminations="4")
        self.assertEqual(self.rows().count(),4); self.assertIn("4 / — / 0",self.row(0).inner_text())
        p.reload(); self.connected(); self.assertEqual(self.rows().count(),4)
        self.edit(0,map="Nepal"); self.assertIn("Nepal",self.row(0).inner_text())
        p.once("dialog",lambda d:d.dismiss()); self.row(0).get_by_role("button",name="Edit").click(); p.locator("#remove-match").click(); self.assertEqual(self.rows().count(),4)
        p.once("dialog",lambda d:d.accept()); p.locator("#remove-match").click(); self.assertEqual(self.rows().count(),3)

    def test_closing_a_form_does_not_save(self):
        p=self.page; self.row(0).get_by_role("button",name="Edit").click(); p.locator("#match-form [name=hero]").fill("Ana")
        p.get_by_role("button",name="Cancel").click(); self.assertNotIn("Ana",self.row(0).inner_text())
        self.row(0).get_by_role("button",name="Edit").click(); p.locator("#match-form [name=deaths]").fill("-1"); p.get_by_role("button",name="Save entry").click()
        self.assertTrue(p.locator("#match-dialog").is_visible())

    def test_correction_keeps_later_report_and_stats(self):
        self.edit(0,hero="Ana")
        (self.root/"m3"/"coaching-report.md").write_text("# New",encoding="utf-8")
        (self.root/"m3"/"match-stats.json").write_text(json.dumps({"schemaVersion":1,"map":"Nepal","stats":{"deaths":6}}),encoding="utf-8")
        self.page.locator("#refresh").click(); self.row(0).get_by_text("Nepal").wait_for()
        text=self.row(0).inner_text(); self.assertIn("Ana",text); self.assertIn("/ 6",text); self.assertEqual(self.row(0).locator("[data-report]").count(),1)

    def test_explicit_clear_and_date_update_survive_reload(self):
        p=self.page
        reviewed=self.root/"m1"/"match-stats.json"
        reviewed.write_text(json.dumps({"schemaVersion":1,"stats":{"deaths":5}}),encoding="utf-8")
        p.locator("#refresh").click(); self.row(2).get_by_text("— / — / 5").wait_for()
        self.edit(2,result="unknown",deaths="",hero="Ana")
        self.assertIn("UNKNOWN",self.row(2).inner_text())
        self.assertIn("— / — / —",self.row(2).inner_text())
        path=self.root/"m1"/"capture.json"; info=json.loads(path.read_text()); info["captured_at"]="2027-01-02T10:00:00-08:00"; path.write_text(json.dumps(info))
        p.reload(); self.connected()
        self.assertIn("Ana",self.row(0).inner_text())
        self.assertIn("UNKNOWN",self.row(0).inner_text())
        self.assertIn("— / — / —",self.row(0).inner_text())
        self.row(0).get_by_role("button",name="Edit").click()
        p.once("dialog",lambda d:d.accept()); p.locator("#remove-match").click()
        self.assertIn("WIN",self.row(0).inner_text())
        self.assertIn("— / — / 5",self.row(0).inner_text())

    def test_goals(self):
        p=self.page; p.locator("#add-goal").click(); p.locator("#goal-form [name=title]").fill("Use cover"); p.locator("#goal-form [name=target]").fill("2"); p.locator("#goal-form [name=progress]").fill("3")
        p.get_by_role("button",name="Save goal").click(); self.assertIn("not exceeding",p.locator("#goal-error").inner_text())
        p.locator("#goal-form [name=progress]").fill("0"); p.get_by_role("button",name="Save goal").click()
        p.locator("[data-increment]").focus(); p.keyboard.press("Enter"); p.keyboard.press("Enter")
        self.assertIn("2 / 2",p.locator("#goal-list").inner_text()); self.assertTrue(p.locator("[data-increment]").is_disabled())
        p.reload(); self.connected(); self.assertIn("2 / 2",p.locator("#goal-list").inner_text())
        p.locator("[data-goal]").click(); p.once("dialog",lambda d:d.accept()); p.locator("#remove-goal").click(); self.assertEqual(p.locator("[data-goal]").count(),0)

    def test_sample_data_is_separate(self):
        p=self.page; p.locator("#demo").click(); self.assertEqual(self.rows().count(),10); self.assertTrue(p.locator("#add-match").is_disabled())
        p.locator("#trend button").first.click(); self.assertTrue(p.locator("#report-dialog").is_visible()); p.keyboard.press("Escape")
        p.locator("#demo").click(); self.assertEqual(self.rows().count(),3)

    def test_backup_and_restore(self):
        p=self.page; p.locator("#add-match").click(); self.fill(hero="Ana")
        with p.expect_download() as d: p.locator("#backup").click()
        saved=self.root/"backup.json"; d.value.save_as(saved); p.evaluate("localStorage.clear()"); p.reload(); self.connected(); self.assertEqual(self.rows().count(),3)
        p.once("dialog",lambda x:x.accept()); p.locator("#restore-file").set_input_files(saved); self.rows().nth(3).wait_for()
        bad=self.root/"bad.json"; bad.write_text("{}"); seen=[]; p.once("dialog",lambda x:(seen.append(x.message),x.accept()))
        p.locator("#restore-file").set_input_files(bad); p.wait_for_timeout(200); self.assertIn("Import failed",seen[0]); self.assertEqual(self.rows().count(),4)

    def test_refresh_gives_feedback_and_offline_is_explained(self):
        p=self.page; self.assertIn("Updated",p.locator("#updated").inner_text())
        capture(self.root,"m4",captured_at="2027-01-01T12:00:00-08:00"); p.locator("#refresh").click(); self.rows().nth(3).wait_for()
        p.route("**/api/matches",lambda r:r.abort()); p.locator("#refresh").click(); p.get_by_text("Local service unavailable",exact=False).wait_for()
        self.assertIn("dashboard.bat",p.locator("#banner").inner_text()); self.assertEqual(self.rows().count(),4)

    def test_does_not_claim_offline_while_loading(self):
        p=self.page; p.route("**/api/matches",lambda r:None); p.reload(); self.assertFalse(p.locator("#banner").is_visible()); self.assertIn("Connecting",p.locator("#status").inner_text())

    def test_fits_common_screen_sizes(self):
        for w,h in ((1920,1080),(1024,768),(768,1024),(390,844)):
            self.page.set_viewport_size({"width":w,"height":h})
            with self.subTest(width=w): self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"),w)

    def test_form_buttons_stay_visible_on_short_screens(self):
        p=self.page; p.set_viewport_size({"width":1280,"height":600}); self.row(0).get_by_role("button",name="Edit").click()
        box=p.get_by_role("button",name="Save entry").bounding_box(); dialog=p.locator("#match-dialog").bounding_box()
        self.assertLessEqual(box["y"]+box["height"],dialog["y"]+dialog["height"])

    def test_dialogs_are_named_for_screen_readers(self):
        for d in ("match","goal","report"): self.assertEqual(self.page.locator(f"#{d}-dialog").get_attribute("aria-labelledby"),f"{d}-heading")

if __name__=="__main__": unittest.main()
