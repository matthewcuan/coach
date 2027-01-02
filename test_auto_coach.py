import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import threading
import queue
import shutil
import base64
import io
import auto_coach as ac

class TestPreferences(unittest.TestCase):
    def test_history_folder_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings=Path(tmp)/"preferences"/"settings.json"
            folder=Path(tmp)/"private synced folder"
            ac.save_history_folder(folder,settings)
            self.assertEqual(ac.load_history_folder(settings),folder)
            self.assertEqual(json.loads(settings.read_text()),{"history_folder":str(folder)})

    def test_invalid_or_missing_settings_fall_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings=Path(tmp)/"settings.json"
            default=Path.home()/"Videos"/"ReplayCoachAuto"
            self.assertEqual(ac.load_history_folder(settings),default)
            for content in ("invalid JSON","[]",'{"history_folder":""}','{"history_folder":42}'):
                settings.write_text(content)
                self.assertEqual(ac.load_history_folder(settings),default)

class TestHistory(unittest.TestCase):
    def test_match_start_is_readable(self):
        self.assertEqual(ac.match_time("2027-01-01T18:31:00.022626-08:00"),"Fri Jan 1, 2027  6:31 PM")
        self.assertEqual(ac.match_time("2026-12-31T00:05:45-08:00"),"Thu Dec 31, 2026  12:05 AM")

    def test_unreadable_match_start_is_unknown(self):
        for value in (None,"","yesterday",5):
            with self.subTest(value=value): self.assertEqual(ac.match_time(value),"Unknown")

class TestDetection(unittest.TestCase):
    def test_start_cue_with_words_joined_by_ocr(self):
        # Real reading of the attack setup bar on Havana; it hid the start of attack-first matches.
        self.assertEqual(ac.classify("oe PREPARETO ATTACK lb",""),("start","prepare to attack"))
        self.assertEqual(ac.classify("unprepare to attack",""),("none",""))

    def test_screen_cues(self):
        self.assertEqual(ac.classify("ASSEMBLE YOUR TEAM",""),("start","assemble your team"))
        self.assertEqual(ac.classify(""," VICTORY! "),("end","victory"))
        self.assertEqual(ac.classify("","our victory is near"),("none",""))
        self.assertEqual(ac.classify("","ROUND COMPLETE"),("none",""))
    def test_debounce_and_rounds(self):
        d=ac.Detector(confirm=2,min_seconds=60,cooldown=20)
        self.assertIsNone(d.step("start","assemble your team",0))
        self.assertEqual(d.step("start","assemble your team",2),("start","assemble your team"))
        d.mark_start(2)
        self.assertIsNone(d.step("end","defeat",5))
        self.assertIsNone(d.step("end","defeat",7))
        self.assertIsNone(d.step("start","prepare to attack",80))
        self.assertIsNone(d.step("end","victory",100))
        self.assertEqual(d.step("end","victory",102),("stop","victory"))
        d.mark_stop(102)
        self.assertIsNone(d.step("start","assemble your team",124))
        self.assertIsNone(d.step("start","assemble your team",126))
        self.assertIsNone(d.step("none","",128))
        self.assertIsNone(d.step("start","assemble your team",130))
        self.assertEqual(d.step("start","assemble your team",132),("start","assemble your team"))
    @unittest.skipUnless(shutil.which("tesseract"),"Tesseract required")
    def test_rendered_screen_ocr(self):
        from PIL import Image, ImageDraw, ImageFont
        image=Image.new("RGB",(1600,900),(25,35,52))
        draw=ImageDraw.Draw(image)
        try: font=ImageFont.truetype("DejaVuSans.ttf",64)
        except OSError: font=ImageFont.truetype("arial.ttf",64)
        draw.text((800,125),"ASSEMBLE YOUR TEAM",font=font,anchor="mm",fill="white")
        buf=io.BytesIO(); image.save(buf,format="PNG")
        class Fake:
            def request(self,kind,params):
                self.params=params
                return {"imageData":"data:image/png;base64,"+base64.b64encode(buf.getvalue()).decode()}
        f=Fake()
        self.assertEqual(ac.classify(*ac.screenshot_text(f,"Overwatch",ac.ocr_exe())),("start","assemble your team"))
        self.assertEqual(f.params["sourceName"],"Overwatch")
        image=Image.new("RGB",(1600,900),(25,35,52))
        ImageDraw.Draw(image).text((800,430),"VICTORY!",font=font,anchor="mm",fill="#ffcf59")
        buf=io.BytesIO(); image.save(buf,format="PNG")
        self.assertEqual(ac.classify(*ac.screenshot_text(f,"Overwatch",ac.ocr_exe())),("end","victory"))
    def read_game_strip(self,name,position):
        """Run a strip of a real 1600x900 game screenshot through the live OCR path."""
        from PIL import Image
        image=Image.new("RGB",(1600,900),(70,90,150))
        with Image.open(Path(__file__).parent/"test_images"/name) as strip: image.paste(strip,position)
        buf=io.BytesIO(); image.save(buf,format="PNG")
        client=SimpleNamespace(request=lambda *a:{"imageData":"data:image/png;base64,"+base64.b64encode(buf.getvalue()).decode()})
        return ac.classify(*ac.screenshot_text(client,"Overwatch",ac.ocr_exe()))
    @unittest.skipUnless(shutil.which("tesseract"),"Tesseract required")
    def test_result_in_post_match_header(self):
        self.assertEqual(self.read_game_strip("summary-defeat.png",(0,0)),("end","defeat"))
    @unittest.skipUnless(shutil.which("tesseract"),"Tesseract required")
    def test_result_on_rank_screen(self):
        self.assertEqual(self.read_game_strip("rank-defeat.png",(0,81)),("end","defeat"))
        self.assertEqual(self.read_game_strip("rank-victory.png",(0,81)),("end","victory"))
    def test_header_result_needs_leaving_game_text(self):
        self.assertEqual(ac.header_result("KMEEEAT =","LEAVING GAMEIN: 1 9"),"defeat")
        self.assertEqual(ac.header_result("VICTQRY","LEAVING GAME IN: 7"),"victory")
        self.assertEqual(ac.header_result("DEFEAT","MATCH TIME: 11:05"),"")
        self.assertEqual(ac.header_result("=","LEAVING GAME IN: 7"),"")
    def test_tesseract_55_header_alias_requires_countdown_and_enabled_result(self):
        self.assertEqual(ac.header_result("KNHEEEAT","LEAVING GAME IN: #7"),"defeat")
        self.assertEqual(ac.header_result("KNHEEEAT","MATCH TIME: 11:05"),"")
        self.assertEqual(ac.header_result("KNHEEEAT","LEAVING GAME IN: #7",("victory","draw")),"")
        self.assertEqual(ac.header_result("UNRELATED","LEAVING GAME IN: #7"),"")

    def test_timeout(self):
        d=ac.Detector(max_seconds=100)
        d.mark_start(0)
        self.assertEqual(d.step("none","",100),("stop","timeout"))

def make_run(folder, ai=True):
    return ac.Run("Overwatch","",4455,folder,"Zenyatta","Gold","positioning",1080,ac.START,ac.END,ai,"fake",3,"Player")

class TestAnalysis(unittest.TestCase):
    def test_ai_cleanup_and_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); folder=root/"match"; folder.mkdir()
            (folder/"part-01.mp4").write_bytes(b"dummy")
            (folder/"manifest.json").write_text(json.dumps({"parts":[{"file":"part-01.mp4","source_offset_seconds":0}]}))
            (folder/"coaching-prompt.txt").write_text("Sample prompt")
            class FakeFiles:
                deleted=[]
                def create(self,**kw):
                    self.created=kw["purpose"]; return SimpleNamespace(id="file-123")
                def delete(self,fid): self.deleted.append(fid)
            class FakeResponses:
                def create(self,**kw):
                    self.kw=kw
                    return SimpleNamespace(output_text="Observed positioning.",status="completed",
                        output=[SimpleNamespace(type="video_read_call_output",output=SimpleNamespace(frames=[{"timestamp_seconds":0}]))],usage=None)
            fake=SimpleNamespace(files=FakeFiles(),responses=FakeResponses(),close=lambda:None)
            p=ac.ai_report(folder,make_run(root),lambda s:None,lambda **kw:fake)
            self.assertIn("Observed positioning.",p.read_text())
            self.assertEqual(fake.files.deleted,["file-123"])
            self.assertEqual(fake.responses.kw["tools"],[{"type":"video_read","execution":"server"}])
            self.assertFalse(fake.responses.kw["store"])
            self.assertEqual(fake.responses.kw["input"][0]["content"][-1]["file_id"],"file-123")
    def test_cleanup_after_failed_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); folder=root/"match"; folder.mkdir()
            (folder/"part-01.mp4").write_bytes(b"dummy")
            (folder/"manifest.json").write_text(json.dumps({"parts":[{"file":"part-01.mp4","source_offset_seconds":0}]}))
            (folder/"coaching-prompt.txt").write_text("Sample")
            deleted=[]
            def error(**kw): raise RuntimeError("API unavailable")
            fake=SimpleNamespace(files=SimpleNamespace(create=lambda **kw:SimpleNamespace(id="file-1"),delete=deleted.append),
                                 responses=SimpleNamespace(create=error),close=lambda:None)
            with self.assertRaisesRegex(RuntimeError,"API unavailable"):
                ac.ai_report(folder,make_run(root),lambda s:None,lambda **kw:fake)
            self.assertEqual(deleted,["file-1"])
            self.assertFalse((folder/"coaching-report.md").exists())
    def test_no_upload_without_opt_in(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(RuntimeError,"not enabled"):
                ac.ai_report(Path(tmp),make_run(Path(tmp),False))

class TestMonitor(unittest.TestCase):
    def test_synthetic_complete_match(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); source=root/"obs.mp4"; source.write_bytes(b"synthetic")
            run=make_run(root)
            commands=queue.Queue(); jobs=[]
            class Stop:
                done=False
                def is_set(self): return self.done
                def wait(self, seconds): return self.done
            stop=Stop()
            class Fake:
                active=False
                ops=[]
                def request(self,k,p=None):
                    self.ops.append(k)
                    if k=="GetRecordStatus": return {"outputActive":self.active}
                    if k=="StartRecord": self.active=True
                    if k=="StopRecord": self.active=False; return {"outputPath":str(source)}
                def close(self): pass
            fake=Fake()
            frames=iter([("",""),("ASSEMBLE YOUR TEAM",""),("ASSEMBLE YOUR TEAM",""),("",""),
                         ("","VICTORY"),("","VICTORY")])
            def read(*args):
                try: return next(frames)
                except StopIteration: stop.done=True; return "",""
            with patch.object(ac,"ocr_exe",return_value="fake"),patch.object(ac.time,"monotonic",side_effect=[0,2,85,90,92,94,96,98,100,102,104]):
                ac.monitor(run,commands,stop,lambda *a:jobs.append(a),lambda s:None,lambda s:None,lambda *a:fake,read)
            self.assertEqual(fake.ops.count("StartRecord"),1)
            self.assertEqual(fake.ops.count("StopRecord"),1)
            self.assertEqual(len(jobs),1)
            self.assertEqual(jobs[0][2],"victory")
            self.assertTrue(jobs[0][-1])

    def run_monitor(self, frames, fake, root):
        """Feed frames to the monitor; an Exception frame is a failed screenshot."""
        class Stop:
            done=False
            def is_set(self): return self.done
            def wait(self, seconds): return self.done
        stop=Stop(); jobs=[]; logs=[]; clock=iter(range(0,100000,100)); feed=iter(frames)
        def read(*args):
            frame=next(feed,None)
            if frame is None: stop.done=True; return "",""
            if isinstance(frame,Exception): raise frame
            return frame
        with patch.object(ac,"ocr_exe",return_value="fake"),patch.object(ac.time,"monotonic",side_effect=lambda:next(clock)),patch.object(ac.time,"sleep"):
            ac.monitor(make_run(root),queue.Queue(),stop,lambda *a:jobs.append(a),logs.append,lambda s:None,lambda *a:fake,read)
        return jobs,logs

    def test_lost_capture_saves_match_and_keeps_watching(self):
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/"obs.mp4"; source.write_bytes(b"synthetic")
            fake=FakeRecorder(source)
            begin=[("ASSEMBLE YOUR TEAM","")]*2
            frames=[("","")]+begin+[RuntimeError("no source")]*25+[("","")]+begin+[("","VICTORY")]*2
            jobs,_=self.run_monitor(frames,fake,Path(tmp))
            self.assertEqual([j[4] for j in jobs],["capture lost","victory"])
            self.assertFalse(jobs[0][-1])  # Uncertain footage is never auto-uploaded.
            self.assertFalse(fake.active)

    def test_monitor_waits_when_game_is_not_open_yet(self):
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/"obs.mp4"; source.write_bytes(b"synthetic")
            frames=[RuntimeError("no source")]*15+[("ASSEMBLE YOUR TEAM","")]*2+[("","VICTORY")]*2
            jobs,_=self.run_monitor(frames,FakeRecorder(source),Path(tmp))
            self.assertEqual([j[4] for j in jobs],["victory"])

    def test_monitor_stops_when_obs_connection_is_lost(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake=FakeRecorder(Path(tmp)/"obs.mp4"); original=fake.request; calls=[]
            def request(kind,params=None):
                calls.append(kind)
                if len(calls)>1: raise ConnectionError("OBS closed")
                return original(kind,params)
            fake.request=request
            _,logs=self.run_monitor([("","")]+[ConnectionError("OBS closed")]*40,fake,Path(tmp))
            self.assertIn("Monitor stopped: OBS closed",logs)

    def test_match_queued_only_after_obs_finishes_writing(self):
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/"obs.mp4"; source.write_bytes(b"synthetic")
            fake=FakeRecorder(source,finishing=3)
            frames=[("","")]+[("ASSEMBLE YOUR TEAM","")]*2+[("","VICTORY")]*2
            jobs,_=self.run_monitor(frames,fake,Path(tmp))
            self.assertEqual(len(jobs),1)
            self.assertEqual(fake.finishing,0)

    def test_processing_waits_for_readable_recording(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); order=[]
            def ready(source): order.append("ready"); return 60.0
            def fake_prepare(*args): order.append("prepare"); return root
            with patch.object(ac,"wait_ready",side_effect=ready,create=True),patch.object(ac,"prepare",side_effect=fake_prepare),patch.object(ac,"media_info",return_value=60.0):
                ac.process_match(root/"obs.mp4",make_run(root,False),"victory","","victory",lambda s:None)
            self.assertEqual(order,["ready","prepare"])

class TestLaunch(unittest.TestCase):
    def launch(self, listening, running):
        started=[]; replies=iter(listening)
        with patch.object(ac,"obs_listening",side_effect=lambda port:next(replies)),patch.object(ac,"obs_running",return_value=running),\
             patch.object(ac,"start_obs",side_effect=lambda:started.append(1)),patch.object(ac.time,"sleep"):
            try: ac.ensure_obs(4455,lambda s:None,attempts=3); error=""
            except RuntimeError as exc: error=str(exc)
        return len(started),error
    def test_obs_already_available_is_left_alone(self):
        self.assertEqual(self.launch([True],True),(0,""))
    def test_closed_obs_is_started(self):
        self.assertEqual(self.launch([False,False,True],False),(1,""))
    def test_open_obs_without_websocket_is_not_started_twice(self):
        started,error=self.launch([False]*4,True)
        self.assertEqual(started,0)
        self.assertIn("WebSocket",error)

class FakeRecorder:
    """OBS stand-in that stays active for `finishing` status polls after StopRecord."""
    def __init__(self,source,finishing=0):
        self.source=source; self.active=False; self.stopping=False; self.finishing=finishing
    def request(self,kind,params=None):
        if kind=="StartRecord": self.active=True; self.stopping=False
        if kind=="StopRecord": self.stopping=True; return {"outputPath":str(self.source)}
        if kind=="GetRecordStatus":
            if self.stopping:
                self.active=self.finishing>0
                self.finishing=max(0,self.finishing-1)
            return {"outputActive":self.active}
        return {}
    def close(self): pass

if __name__=="__main__": unittest.main()
