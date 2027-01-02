import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch
import replay_coach as rc

class TestCapture(unittest.TestCase):
    def test_record_stop(self):
        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp)/"original file.mkv"
            video.write_bytes(b"sample")
            class FakeOBS:
                def __init__(self,*args): self.calls=[]
                def request(self,kind):
                    self.calls.append(kind)
                    return {"outputActive":False} if kind=="GetRecordStatus" else {"outputPath":str(video)}
                def close(self): self.calls.append("close")
            fake=FakeOBS()
            stop=threading.Event(); stop.set()
            with patch.object(rc,"OBS",return_value=fake),patch.object(rc,"media_info",return_value=60.0):
                self.assertEqual(rc.record("pw",4455,0,stop,lambda x:None),video)
            self.assertEqual(fake.calls,["GetRecordStatus","StartRecord","StopRecord","GetRecordStatus","close"])
    def test_record_waits_until_obs_finishes_writing(self):
        with tempfile.TemporaryDirectory() as tmp:
            video=Path(tmp)/"recording.mkv"; video.write_bytes(b"unfinished")
            class FakeOBS:
                stopping=0
                def request(self,kind):
                    if kind=="StopRecord":
                        self.stopping=3; return {"outputPath":str(video)}
                    if kind=="GetRecordStatus":
                        active=self.stopping>0
                        self.stopping=max(0,self.stopping-1)
                        return {"outputActive":active}
                    return {}
                def close(self): pass
            fake=FakeOBS(); stop=threading.Event(); stop.set()
            with patch.object(rc,"OBS",return_value=fake),patch.object(rc.time,"sleep"),patch.object(rc,"media_info",return_value=60.0):
                rc.record("",4455,0,stop,lambda x:None)
            self.assertEqual(fake.stopping,0)
    def test_wait_ready_retries_unfinished_file(self):
        # Unfinished MP4 fails to probe; unfinished MKV has no duration.
        errors=[subprocess.CalledProcessError(1,"ffprobe"),KeyError("duration"),60.0]
        with patch.object(rc,"media_info",side_effect=errors),patch.object(rc.time,"sleep"):
            self.assertEqual(rc.wait_ready("recording.mkv"),60.0)
    def test_wait_ready_gives_up_with_clear_error(self):
        with patch.object(rc,"media_info",side_effect=KeyError("duration")),patch.object(rc.time,"sleep"):
            with self.assertRaisesRegex(RuntimeError,"not readable"):
                rc.wait_ready("recording.mkv")
    def test_wrong_password_is_explained(self):
        # OBS closes the connection on a bad password, so the next read is empty.
        import websocket
        hello=json.dumps({"op":0,"d":{"authentication":{"salt":"s","challenge":"c"}}})
        class FakeSocket:
            replies=[hello,""]
            def recv(self): return self.replies.pop(0)
            def send(self,data): pass
            def close(self): pass
        with patch.object(websocket,"create_connection",return_value=FakeSocket()):
            with self.assertRaisesRegex(RuntimeError,"password"):
                rc.OBS("wrong")
    def test_blank_password_uses_saved_obs_password(self):
        with tempfile.TemporaryDirectory() as tmp:
            config=Path(tmp)/"obs-studio/plugin_config/obs-websocket/config.json"
            with patch.dict(rc.os.environ,{"APPDATA":tmp}):
                self.assertEqual(rc.obs_password(""),"")
                config.parent.mkdir(parents=True)
                config.write_text(json.dumps({"server_password":"saved"}))
                self.assertEqual(rc.obs_password(""),"saved")
                self.assertEqual(rc.obs_password("typed"),"typed")
    def test_existing_recording_not_stopped(self):
        class FakeOBS:
            def request(self,kind):
                self.kind=kind
                return {"outputActive":True}
            def close(self): pass
        fake=FakeOBS()
        with patch.object(rc,"OBS",return_value=fake):
            with self.assertRaisesRegex(RuntimeError,"already recording"):
                rc.record("",4455,1,threading.Event())
        self.assertEqual(fake.kind,"GetRecordStatus")

@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
class TestPrepare(unittest.TestCase):
    def test_split_and_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            src=folder/"original.mkv"
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i",
                "testsrc2=size=320x180:rate=12","-f","lavfi","-i",
                "sine=frequency=440:sample_rate=44100","-t","32","-c:v","libx264",
                "-c:a","aac",str(src)],check=True)
            original=src.read_bytes()
            out=rc.prepare(src,folder/"out",rc.Match(code="TEST01",speed=2,chunk=30,trim=1),lambda x:None)
            data=json.loads((out/"manifest.json").read_text())
            self.assertEqual(len(data["parts"]),2)
            self.assertEqual(data["parts"][0]["source_offset_seconds"],1)
            self.assertEqual(data["parts"][1]["source_offset_seconds"],31)
            self.assertAlmostEqual(data["parts"][0]["duration_seconds"],30,delta=.15)
            self.assertAlmostEqual(data["parts"][1]["duration_seconds"],1,delta=.15)
            self.assertEqual(data["playback_speed_during_recording"],2)
            self.assertEqual(src.read_bytes(),original)
            self.assertTrue((out/"coaching-prompt.txt").is_file())
            for p in data["parts"]:
                result=subprocess.check_output(["ffprobe","-v","error","-show_streams","-of","json",str(out/p["file"])])
                self.assertEqual([s["codec_type"] for s in json.loads(result)["streams"]],["video"])
                self.assertEqual(json.loads(result)["streams"][0]["height"],180)
    @unittest.skipUnless(hasattr(subprocess,"BELOW_NORMAL_PRIORITY_CLASS"),"Windows priority classes required")
    def test_encoding_yields_to_match_detection(self):
        with tempfile.TemporaryDirectory() as tmp:
            src=Path(tmp)/"clip.mp4"
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","testsrc2=size=320x180:rate=12","-t","2",str(src)],check=True)
            with patch.object(rc.subprocess,"run",wraps=subprocess.run) as run:
                rc.prepare(src,Path(tmp)/"out",rc.Match(),lambda x:None)
            encodes=[c for c in run.call_args_list if "libx264" in c.args[0]]
            self.assertEqual([c.kwargs.get("creationflags") for c in encodes],[subprocess.BELOW_NORMAL_PRIORITY_CLASS])

    def test_invalid_no_video(self):
        with tempfile.TemporaryDirectory() as tmp:
            src=Path(tmp)/"audio.wav"
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","sine=frequency=440","-t","1",str(src)],check=True)
            with self.assertRaisesRegex(ValueError,"no video"):
                rc.prepare(src,tmp,rc.Match())

if __name__=="__main__":
    unittest.main()
