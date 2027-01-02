"""Replay Coach: local OBS capture and video preparation. Python 3.10+."""
from __future__ import annotations
import base64
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
import time
import uuid
from datetime import datetime
from dataclasses import dataclass

def tool(name):
    path = shutil.which(name)
    if not path:
        raise RuntimeError(f"{name} is not on PATH. Install FFmpeg and restart Replay Coach.")
    return path

def media_info(source):
    p = subprocess.run([tool("ffprobe"), "-v", "error", "-show_format", "-show_streams",
                        "-of", "json", str(source)], capture_output=True, text=True, check=True)
    data = json.loads(p.stdout)
    if not any(s.get("codec_type") == "video" for s in data.get("streams", [])):
        raise ValueError("The input contains no video track.")
    duration = float(data["format"]["duration"])
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("Could not determine a valid recording duration.")
    return duration

def wait_ready(source, attempts=20):
    """Return the duration once a just-stopped recording is finalized and readable."""
    for attempt in range(attempts):
        try:
            return media_info(source)
        except (subprocess.CalledProcessError, KeyError, ValueError) as exc:
            error = exc
        if attempt < attempts - 1:
            time.sleep(0.5)
    raise RuntimeError(f"Recording is not readable: {source}") from error

def clean_label(value):
    return re.sub(r"[^a-zA-Z0-9_-]", "-", value.strip())[:40].strip("-_") or "match"

@dataclass(frozen=True)
class Match:
    code: str = ""
    player: str = ""
    hero: str = ""
    rank: str = ""
    goal: str = ""
    speed: float = 1.0
    height: int = 1080
    chunk: int = 180
    trim: float = 0.0
    audio: bool = False

def prepare(source, destination, settings, log=print):
    source = Path(source).resolve()
    if not source.is_file():
        raise FileNotFoundError(source)
    ffmpeg = tool("ffmpeg")
    duration = media_info(source)
    if settings.speed not in (1.0, 2.0) or settings.height not in (720, 1080):
        raise ValueError("Invalid speed or resolution.")
    if not 30 <= settings.chunk <= 600 or not 0 <= settings.trim < duration:
        raise ValueError("Invalid clip duration or trim.")
    folder = Path(destination).expanduser() / (
        datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + clean_label(settings.code)
        + "-" + uuid.uuid4().hex[:5])
    folder.mkdir(parents=True, exist_ok=False)
    count = math.ceil((duration - settings.trim) / settings.chunk)
    parts = []
    for i in range(count):
        start = settings.trim + i * settings.chunk
        length = min(settings.chunk, duration - start)
        name = f"part-{i+1:02d}.mp4"
        part = folder / name
        temp = folder / f"part-{i+1:02d}.partial.mp4"
        log(f"Encoding {i+1}/{count}: {start:.1f}s to {start+length:.1f}s")
        # Accurate seek, preserve aspect ratio, never upscale. No camera/mic audio by default.
        cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
               "-ss", f"{start:.6f}", "-i", str(source), "-t", f"{length:.6f}",
               "-map", "0:v:0", "-vf",
               f"scale=-2:min({settings.height}\\,ih):flags=lanczos,fps=30",
               "-c:v", "libx264", "-preset", "fast", "-crf", "23",
               "-maxrate", "3500k" if settings.height == 1080 else "2400k",
               "-bufsize", "7000k" if settings.height == 1080 else "4800k",
               "-pix_fmt", "yuv420p", "-map_metadata", "-1", "-map_chapters", "-1"]
        cmd += ["-map", "0:a:0?", "-c:a", "aac", "-b:a", "96k"] if settings.audio else ["-an"]
        cmd += ["-movflags", "+faststart", str(temp)]
        # Low priority: a slowed screen reader can miss the start of the next match.
        proc = subprocess.run(cmd, capture_output=True, text=True,
                              creationflags=getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0))
        if proc.returncode:
            temp.unlink(missing_ok=True)
            raise RuntimeError(f"Encoding failed; original untouched. Partial batch: {folder}\n{proc.stderr[-2500:]}")
        try:
            actual = media_info(temp)
        except Exception:
            temp.unlink(missing_ok=True)
            raise
        temp.replace(part)
        parts.append({"file": name, "source_offset_seconds": round(start,3),
                      "duration_seconds": round(actual,3), "bytes": part.stat().st_size})
    manifest = {"format": 1, "replay_code": settings.code, "player": settings.player,
                "hero": settings.hero, "rank": settings.rank, "goal": settings.goal,
                "playback_speed_during_recording": settings.speed,
                "trimmed_recording_seconds": settings.trim, "parts": parts,
                "note": "Offsets refer to the original video, not match clock. Use visible HUD when possible. At 2x, 1 video second is approximately 2 in-game seconds only during uninterrupted playback."}
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    prompt = """Analyze these Overwatch replay clips as one match. I am the player identified below.
Give me specific coaching, not just a stat summary. Review fight positioning, sightlines,
cover, rotations, engagement timing, target priority, cooldowns, ult usage, avoidable deaths,
mechanics (only where the video supports it), and hero-specific decisions.
For each major mistake: cite the clip filename and video timestamp, describe observed evidence,
what I should have done instead, and why. Distinguish inference from visible evidence;
don't invent events or assume unseen teammates' perspectives. If a moment is unclear,
say so. Review the fights I win as well as lose. End with my top three recurring habits,
concrete drills, and measurable goals for the next five matches. At 2x, avoid overconfident
aim assessments and use the visible match clock where available.
"""
    prompt += "\nMatch metadata:\n" + json.dumps(manifest, indent=2, ensure_ascii=False)
    (folder / "coaching-prompt.txt").write_text(prompt, encoding="utf-8")
    log(f"Ready: {folder}")
    return folder

def obs_password(typed):
    """Use the typed password, or the one OBS keeps in its own settings on this PC."""
    if typed: return typed
    path = Path(os.environ.get("APPDATA", "")) / "obs-studio/plugin_config/obs-websocket/config.json"
    try:
        return json.loads(path.read_text(encoding="utf-8-sig")).get("server_password", "")
    except (OSError, ValueError):
        return ""

class OBS:
    """Minimal OBS WebSocket v5 client; only accesses the loopback endpoint."""
    def __init__(self, password, port=4455):
        try:
            import websocket
        except ImportError:
            raise RuntimeError("Missing websocket-client. Run setup.bat first.") from None
        self.ws = websocket.create_connection(f"ws://127.0.0.1:{port}", timeout=5)
        try:
            hello = json.loads(self.ws.recv())
            if hello.get("op") != 0:
                raise RuntimeError("Unexpected OBS WebSocket greeting.")
            identify = {"rpcVersion": 1, "eventSubscriptions": 0}
            auth = hello["d"].get("authentication")
            if auth:
                password = obs_password(password)
                secret = base64.b64encode(hashlib.sha256((password + auth["salt"]).encode()).digest()).decode()
                identify["authentication"] = base64.b64encode(hashlib.sha256((secret + auth["challenge"]).encode()).digest()).decode()
            self.ws.send(json.dumps({"op":1,"d":identify}))
            reply = self.ws.recv()  # Empty when OBS closes the connection on a bad password.
            if not reply or json.loads(reply).get("op") != 2:
                raise RuntimeError("OBS rejected the password. Copy it again from OBS: Tools > WebSocket Server Settings > Show Connect Info.")
        except Exception:
            self.ws.close()
            raise
    def request(self, kind, params=None):
        rid = uuid.uuid4().hex
        self.ws.send(json.dumps({"op":6,"d":{"requestType":kind,"requestId":rid,"requestData":params or {}}}))
        while True:
            response = json.loads(self.ws.recv())
            if response.get("op") == 7 and response["d"].get("requestId") == rid:
                data = response["d"]
                status = data["requestStatus"]
                if not status["result"]:
                    raise RuntimeError(f"OBS {kind}: {status.get('comment', status.get('code'))}")
                return data.get("responseData", {})
    def close(self):
        self.ws.close()

def wait_stopped(client, attempts=60):
    """StopRecord returns before OBS finishes writing; wait until the output is inactive."""
    for _ in range(attempts):
        if not client.request("GetRecordStatus")["outputActive"]:
            return True
        time.sleep(0.5)
    return False

def record(password, port, seconds, stop_event, log=print):
    client = OBS(password, port)
    started = False
    try:
        if client.request("GetRecordStatus")["outputActive"]:
            raise RuntimeError("OBS is already recording. Stop that recording or use Prepare existing file.")
        client.request("StartRecord")
        started = True
        now = time.monotonic()
        log("Recording started. Switch to Overwatch and play the replay now.")
        while not stop_event.wait(0.5):
            if seconds and time.monotonic() - now >= seconds:
                break
            if not client.request("GetRecordStatus")["outputActive"]:
                started = False
                raise RuntimeError("Recording stopped outside Replay Coach. Choose Prepare existing file to process it.")
        result = client.request("StopRecord")
        started = False
        source = Path(result["outputPath"])
        if not wait_stopped(client):
            log("OBS is slow to finish writing the recording.")
        for _ in range(20):
            if source.is_file() and source.stat().st_size > 0:
                wait_ready(source)
                return source
            time.sleep(0.5)
        raise RuntimeError(f"OBS returned a recording path that is unavailable: {source}")
    except Exception:
        if started:
            log("OBS may still be recording. Check OBS and stop manually if necessary; original recording is retained.")
        raise
    finally:
        client.close()

def main():
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox
    import queue
    root = tk.Tk()
    root.title("Replay Coach • Overwatch")
    root.geometry("760x750")
    root.minsize(660, 650)
    root.columnconfigure(0, weight=1)
    root.rowconfigure(1, weight=1)
    style = ttk.Style(root)
    style.configure("Title.TLabel", font=("Segoe UI", 22, "bold"))
    style.configure("Sub.TLabel", font=("Segoe UI", 10))
    head = ttk.Frame(root, padding=(20,16))
    head.grid(sticky="ew")
    ttk.Label(head, text="Replay Coach", style="Title.TLabel").pack(anchor="w")
    ttk.Label(head, text="Capture a replay or prepare an existing recording for AI coaching.", style="Sub.TLabel").pack(anchor="w", pady=(3,0))
    body = ttk.Frame(root, padding=(20,0,20,16))
    body.grid(row=1, column=0, sticky="nsew")
    body.columnconfigure(0, weight=1)
    body.rowconfigure(4, weight=1)
    match = ttk.LabelFrame(body, text="Match details", padding=10)
    match.grid(row=0, sticky="ew")
    match.columnconfigure(1, weight=1); match.columnconfigure(3, weight=1)
    values = {}
    def field(parent, key, label, default, row, col=0, options=None, masked=False):
        ttk.Label(parent, text=label).grid(row=row,column=col,sticky="w",padx=(0,8),pady=3)
        var = tk.StringVar(value=str(default))
        values[key] = var
        if options:
            entry=ttk.Combobox(parent,textvariable=var,values=options,state="readonly",width=13)
        else:
            entry=ttk.Entry(parent,textvariable=var,show="*" if masked else "",width=18)
        entry.grid(row=row,column=col+1,sticky="ew",padx=(0,12),pady=3)
        return entry
    field(match,"code","Replay code","",0)
    field(match,"player","BattleTag / player","",0,2)
    field(match,"hero","Hero","",1)
    field(match,"rank","Current rank","",1,2)
    field(match,"goal","Goal / focus","",2)
    field(match,"speed","Recorded at","1x",2,2,["1x","2x"])
    settings = ttk.LabelFrame(body, text="Capture & export", padding=10)
    settings.grid(row=1,sticky="ew",pady=9)
    settings.columnconfigure(1,weight=1); settings.columnconfigure(3,weight=1)
    field(settings,"password","OBS password","",0,masked=True)
    field(settings,"port","OBS port","4455",0,2)
    field(settings,"minutes","Stop after (min)","0",1)
    field(settings,"height","Max resolution","1080",1,2,["1080","720"])
    field(settings,"chunk","Clip minutes","3",2,options=["1","2","3","5"])
    field(settings,"trim","Skip intro (sec)","0",2,2)
    audio=tk.BooleanVar(value=False)
    ttk.Checkbutton(settings,text="Include first audio track",variable=audio).grid(row=3,column=0,columnspan=2,sticky="w")
    ttk.Label(settings,text="0 min = stop manually.").grid(row=3,column=2,columnspan=2,sticky="w")
    folder=tk.StringVar(value=str(Path.home()/"Videos"/"ReplayCoach"))
    dest=ttk.Frame(body)
    dest.grid(row=2,sticky="ew",pady=(0,9)); dest.columnconfigure(1,weight=1)
    ttk.Label(dest,text="Output folder").grid(row=0,column=0,padx=(0,8))
    ttk.Entry(dest,textvariable=folder).grid(row=0,column=1,sticky="ew")
    def choose_folder():
        p=filedialog.askdirectory()
        if p: folder.set(p)
    ttk.Button(dest,text="Browse",command=choose_folder).grid(row=0,column=2,padx=(6,0))
    buttons=ttk.Frame(body)
    buttons.grid(row=3,sticky="ew",pady=(0,9))
    messages=queue.Queue()
    stop=threading.Event()
    busy=False
    last=None
    def log(msg): messages.put(("log",str(msg)))
    def result(kind,value): messages.put((kind,value))
    def start(mode):
        nonlocal busy
        if busy: return
        try:
            g=lambda k: values[k].get().strip()
            params=Match(g("code"),g("player"),g("hero"),g("rank"),g("goal"),
                         float(g("speed")[0]),int(g("height")),int(g("chunk"))*60,
                         float(g("trim")),audio.get())
            dest_path=folder.get().strip()
            if not dest_path or not math.isfinite(params.trim) or params.trim<0:
                raise ValueError("Choose an output folder and a nonnegative intro trim.")
            tool("ffmpeg"); tool("ffprobe")
            if mode=="record":
                password=values["password"].get()
                port=int(g("port")); minutes=float(g("minutes"))
                if not 1<=port<=65535 or not math.isfinite(minutes) or not 0<=minutes<=180:
                    raise ValueError("Use a valid port and recording duration of 0–180 minutes.")
                seconds=minutes*60
                source=None
            else:
                source=filedialog.askopenfilename(filetypes=[("Video","*.mkv *.mp4 *.webm *.mov *.avi"),("All files","*.*")])
                if not source: return
        except Exception as ex:
            messagebox.showerror("Check settings",str(ex)); return
        busy=True; stop.clear()
        capture_btn.config(state="disabled"); file_btn.config(state="disabled")
        stop_btn.config(state="normal" if mode=="record" else "disabled")
        def worker():
            try:
                if mode=="record":
                    src=record(password,port,seconds,stop,log)
                    result("encoding",None)
                else: src=source
                result("done",prepare(src,dest_path,params,log))
            except Exception as ex: result("error",str(ex))
        threading.Thread(target=worker,daemon=True).start()
    capture_btn=ttk.Button(buttons,text="Start OBS recording",command=lambda:start("record"))
    capture_btn.pack(side="left",padx=(0,6))
    stop_btn=ttk.Button(buttons,text="Stop & prepare",command=stop.set,state="disabled")
    stop_btn.pack(side="left",padx=(0,6))
    file_btn=ttk.Button(buttons,text="Prepare existing file",command=lambda:start("file"))
    file_btn.pack(side="left",padx=(0,6))
    def open_output():
        p=last or Path(folder.get())
        if p.exists():
            if os.name=="nt": os.startfile(str(p))
            else: subprocess.Popen(["xdg-open",str(p)])
        else: messagebox.showinfo("Output","No output yet.")
    ttk.Button(buttons,text="Open output",command=open_output).pack(side="left")
    logbox=tk.Text(body,wrap="word",height=8,font=("Consolas",10),state="disabled")
    logbox.grid(row=4,sticky="nsew")
    def append(s):
        logbox.config(state="normal"); logbox.insert("end",s+"\n")
        logbox.see("end"); logbox.config(state="disabled")
    append("Ready. Set up OBS Game Capture first; see README.md.\nNo files are uploaded automatically. Your original recordings are preserved.")
    def poll():
        nonlocal busy,last
        while True:
            try: kind,msg=messages.get_nowait()
            except queue.Empty: break
            if kind=="log": append(msg)
            elif kind=="encoding": stop_btn.config(state="disabled")
            elif kind in ("done","error"):
                busy=False
                stop_btn.config(state="disabled")
                capture_btn.config(state="normal"); file_btn.config(state="normal")
                if kind=="done":
                    last=msg; append("Complete. Open output and upload clips + coaching prompt to ChatGPT.")
                else: append("ERROR: "+msg); messagebox.showerror("Replay Coach",msg)
        root.after(150,poll)
    def close():
        if busy:
            messagebox.showinfo("Working","Stop the recording and wait for processing before closing.")
        else: root.destroy()
    root.protocol("WM_DELETE_WINDOW",close)
    poll(); root.mainloop()

if __name__=="__main__":
    main()
