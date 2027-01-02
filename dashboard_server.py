"""Serve the Replay Coach dashboard to this computer only."""
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import http.client
import json
import math
from pathlib import Path
import sys
import webbrowser
from auto_coach import load_history_folder

PORT = 8765  # Keep fixed: the browser ties saved goals and corrections to this address.
PAGE = Path(__file__).resolve().parent/"dashboard"/"index.html"
RESULTS = {"victory":"win","defeat":"loss","draw":"draw"}
STATS = ("eliminations","assists","deaths","damage","healing","mitigation")

def result_of(outcome):
    return RESULTS.get(outcome,"unknown") if isinstance(outcome,str) else "unknown"

def text_or_none(value):
    return value.strip() or None if isinstance(value,str) else None

def date_or_none(value):
    try: datetime.fromisoformat(value); return value
    except (TypeError,ValueError): return None

def number_or_none(value):
    if type(value) not in (int,float) or value<0: return None
    try: return value if math.isfinite(value) else None
    except OverflowError: return None

def read_object(path):
    try: value=json.loads(path.read_text(encoding="utf-8"))
    except (OSError,ValueError): return None
    return value if isinstance(value,dict) else None

def load_matches(root):
    """Newest first. Anything the recorder does not know stays null."""
    matches=[]
    for path in sorted(Path(root).glob("*/capture.json"),reverse=True):
        info=read_object(path)
        if info is None: continue
        details=read_object(path.parent/"manifest.json") or {}
        reviewed=read_object(path.parent/"match-stats.json") or {}  # Written by the coach after watching the clips.
        if type(reviewed.get("schemaVersion")) is not int or reviewed["schemaVersion"]!=1: reviewed={}
        stats=reviewed.get("stats") if isinstance(reviewed.get("stats"),dict) else {}
        complete=reviewed.get("complete") if isinstance(reviewed.get("complete"),bool) else None
        try: report=(path.parent/"coaching-report.md").read_text(encoding="utf-8",errors="replace")
        except OSError: report=None
        result=result_of(info.get("detected_outcome"))
        matches.append({"id":path.parent.name,"date":date_or_none(info.get("captured_at")),
            "hero":text_or_none(reviewed.get("hero")) or text_or_none(details.get("hero")),
            "rank":text_or_none(details.get("rank")),"map":text_or_none(reviewed.get("map")),"result":result,
            "durationSeconds":number_or_none(info.get("duration_seconds")),
            # Seeing the result screen does not prove the first round was recorded.
            "complete":False if result=="unknown" else complete,
            "report":report,"stats":{name:number_or_none(stats.get(name)) for name in STATS}})
    return matches

class Handler(BaseHTTPRequestHandler):
    server_version="ReplayCoachDashboard"
    def do_GET(self):
        # A website that points its own name at this computer must not be able to read matches.
        port=self.server.server_address[1]
        if self.headers.get("Host") not in (f"127.0.0.1:{port}",f"localhost:{port}"): return self.send_error(403)
        if self.path in ("/","/index.html"): self.reply(PAGE.read_bytes(),"text/html; charset=utf-8")
        elif self.path=="/api/matches":
            body=json.dumps({"matches":load_matches(self.server.history_folder())}).encode()
            self.reply(body,"application/json")
        else: self.send_error(404)
    def reply(self,body,kind):
        self.send_response(200)
        for name,value in (("Content-Type",kind),("Content-Length",str(len(body))),("Cache-Control","no-store"),
                ("X-Content-Type-Options","nosniff"),("Referrer-Policy","no-referrer"),
                ("Content-Security-Policy","default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                 "img-src 'self' data:; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")):
            self.send_header(name,value)
        self.end_headers(); self.wfile.write(body)
    def log_message(self,*args): pass

class Server(ThreadingHTTPServer):
    allow_reuse_address=False  # On Windows, reuse would let two dashboards share the port.
    daemon_threads=True

def make_server(history_folder,port=PORT):
    server=Server(("127.0.0.1",port),Handler); server.history_folder=history_folder
    return server

def already_running(port=PORT):
    connection=http.client.HTTPConnection("127.0.0.1",port,timeout=2)
    try:
        connection.request("GET","/"); return (connection.getresponse().getheader("Server") or "").startswith(Handler.server_version)
    except (OSError,http.client.HTTPException): return False
    finally: connection.close()

def main():
    url=f"http://127.0.0.1:{PORT}/"
    if already_running(): webbrowser.open(url); return
    try: server=make_server(load_history_folder)
    except OSError: sys.exit(f"Port {PORT} is being used by another program. Close it and try again.")
    print(f"Replay Coach dashboard: {url}\nOnly this computer can open it. Close this window to stop it.",flush=True)
    webbrowser.open(url)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()

if __name__=="__main__": main()
