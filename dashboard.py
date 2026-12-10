"""Run a loopback-only extraction dashboard for a user-owned review workspace."""
import argparse
import hmac
import json
import re
import secrets
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from extraction import live_request
from workspace import Workspace

HERE = Path(__file__).resolve().parent
ASSETS = {"/":("index.html","text/html; charset=utf-8"),"/app.js":("app.js","text/javascript; charset=utf-8"),
          "/style.css":("style.css","text/css; charset=utf-8")}


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def send(self, status, body, mime="application/json", download=False):
        if mime=="application/json":
            body=json.dumps(body,ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type",mime)
        self.send_header("Content-Length",str(len(body)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Content-Security-Policy","default-src 'self'; object-src 'none'; frame-ancestors 'none'")
        if download:
            self.send_header("Content-Disposition",'attachment; filename="DataExtractionSheet.csv"')
        self.end_headers()
        self.wfile.write(body)

    def trusted(self):
        return self.headers.get("Host") in self.server.hosts

    def do_GET(self):
        if not self.trusted():
            return self.send(403,{"error":"Local access only."})
        path=urlsplit(self.path).path
        w=self.server.workspace
        try:
            if path in ASSETS:
                asset,mime=ASSETS[path]
                return self.send(200,(HERE/asset).read_bytes(),mime)
            with w.lock:
                if path=="/api/state":
                    result=w.snapshot() | {"csrf_token":self.server.token,"demo":self.server.demo}
                elif path=="/api/studies":
                    result=w.study_list()
                elif path=="/api/runs":
                    result=[w.public_run(r) for r in reversed(w.data["runs"])]
                elif path=="/api/session-preview":
                    result={"session":w.session,"studies":len(w.data["studies"])}
                elif path=="/api/export":
                    return self.send(200,w.csv_data(),"text/csv; charset=utf-8",True)
                elif path.startswith(("/api/pdf/","/api/studies/")):
                    ident=unquote(path.rsplit("/",1)[1])
                    s=w.data["studies"][ident]
                    if path.startswith("/api/pdf/"):
                        return self.send(200,w.pdf(s).read_bytes(),"application/pdf")
                    result={k:s.get(k) for k in ("id","study","status","audits","notes","error")}
                    result["previous_extraction"] = bool(s["audits"]) and s["status"] in {"redo_queued", "failed", "running", "pending"}
                    result["pdf_url"]="/api/pdf/"+ident if w.pdf(s).is_file() else None
                else:
                    return self.send(404,{"error":"Unknown page."})
                self.send(200,result)
        except (KeyError,FileNotFoundError):
            self.send(404,{"error":"Study or file unavailable."})
        except (ConnectionError,BrokenPipeError):
            pass

    def do_POST(self):
        origin=self.headers.get("Origin")
        if (not self.trusted() or (origin and origin not in {"http://"+host for host in self.server.hosts})
                or not hmac.compare_digest(self.headers.get("X-Dashboard-Token",""),self.server.token)):
            return self.send(403,{"error":"Invalid local request."})
        w=self.server.workspace
        try:
            size=int(self.headers.get("Content-Length","0"))
            if not 0<size<=1_000_000:
                raise ValueError("Invalid request size.")
            p=json.loads(self.rfile.read(size))
            if not isinstance(p,dict):
                raise ValueError("Expected a JSON object.")
            with w.lock:
                result={}
                route=urlsplit(self.path).path
                if route in ("/api/run","/api/preferences"):
                    limit=p.get("limit")
                    model=p.get("model","")
                    if type(limit) is not int or limit<1 or not isinstance(model,str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,80}",model):
                        raise ValueError("Choose a positive batch size and a valid model.")
                    if route=="/api/run":
                        if p.get("session")!=w.session:
                            raise ValueError("Session changed. Refresh and select studies again.")
                        w.start(p.get("selected_ids",[]),limit,model)
                    else:
                        if w.busy():
                            raise ValueError("Wait for the current batch.")
                        w.data.update(model=model,batch_limit=limit)
                        w.save()
                        result={"settings":w.settings()}
                elif route=="/api/pause":
                    if w.busy():
                        w.latest_run["pause_requested"]=True
                        w.save()
                elif route=="/api/redo":
                    if w.busy():
                        raise ValueError("Pause the batch before queuing another extraction.")
                    s=w.data["studies"][str(p.get("id","")).lstrip("#")]
                    s["status"]="redo_queued"
                    w.save()
                elif route=="/api/new-session":
                    if p.get("session")!=w.session:
                        raise ValueError("Refresh before starting over.")
                    w.new_session()
                    result={"settings":w.settings(),"studies":len(w.data["studies"])}
                else:
                    return self.send(404,{"error":"Unknown action."})
                self.send(200,result)
        except (ValueError,KeyError,TypeError,OSError) as exc:
            self.send(400,{"error":str(exc)})


def make_server(workspace, port, demo=False):
    server=ThreadingHTTPServer(("127.0.0.1",port),Handler)
    server.hosts={f"{host}:{server.server_port}" for host in ("127.0.0.1","localhost")}
    server.workspace=workspace
    server.token=secrets.token_urlsafe(32)
    server.demo=demo
    return server


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--workspace",type=Path,help="Folder containing codebook.json, studies.csv and pdfs/")
    mode.add_argument("--demo",action="store_true",help="Run the fictional offline example")
    parser.add_argument("--port",type=int,default=8765)
    parser.add_argument("--no-browser",action="store_true")
    args=parser.parse_args()
    if args.demo:
        from demo import create,offline_request
        root=Path.home()/".systematic-review-dashboard"/"offline-demo"
        create(root)
        requester=offline_request
    else:
        root=args.workspace
        requester=live_request
    # One running process can own a workspace at a time, even on different ports.
    from contextlib import ExitStack
    with ExitStack() as stack:
        lock=stack.enter_context((root/".dashboard.lock").open("a+b"))
        lock.seek(0)
        try:
            if __import__("os").name=="nt":
                import msvcrt
                msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError:
            parser.exit(1,"This workspace is already open.\n")
        server=make_server(Workspace(root,requester),args.port,args.demo)
        stack.callback(server.server_close)
        url=f"http://127.0.0.1:{server.server_port}"
        print(url,flush=True)
        if not args.no_browser:
            threading.Timer(0.2,webbrowser.open,args=(url,)).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__=="__main__":
    main()
