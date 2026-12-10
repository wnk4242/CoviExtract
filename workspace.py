"""Local review inputs, dated sessions and resumable extraction batches."""
import copy
import csv
import hashlib
import io
import json
import os
import re
import threading
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

from extraction import live_request, validate

META = ("Covidence #", "Study", "Title", "PDF")


def now():
    return datetime.now(timezone.utc).isoformat()


def atomic(path, data):
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_bytes(data)
    os.replace(temp, path)


def load_inputs(root):
    book = json.loads((root / "codebook.json").read_text("utf-8-sig"))
    fields = book.get("fields")
    if not isinstance(fields, dict) or not fields or not all(
        isinstance(k, str) and k.strip() and k not in META and isinstance(v, str) and v.strip()
        for k, v in fields.items()
    ):
        raise ValueError("Define named fields and instructions in codebook.json.")
    rows = {}
    with (root / "studies.csv").open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not set(META) <= set(reader.fieldnames or ()) or len(set(reader.fieldnames)) != len(reader.fieldnames):
            raise ValueError("studies.csv requires unique headers including " + ", ".join(META))
        for row in reader:
            ident = row["Covidence #"].lstrip("#")
            if not re.fullmatch(r"[0-9]+", ident) or ident in rows:
                raise ValueError("Each study needs a unique numeric ID.")
            path = Path(row["PDF"])
            if not row["Study"] or not row["Title"] or path.name != row["PDF"] or path.suffix.lower() != ".pdf":
                raise ValueError("Each study needs a citation, title and PDF filename.")
            rows[ident] = {"id":"#"+ident, "study":row["Study"], "title":row["Title"], "pdf":path.name,
                           "values":{k:row.get(k, "") for k in fields}, "status":"pending", "audits":{}}
    if not rows:
        raise ValueError("Add at least one study to studies.csv.")
    return book, rows


class Workspace:
    def __init__(self, root, requester=live_request):
        self.root = Path(root).resolve()
        self.lock = threading.RLock()
        self.request = requester
        self.thread = None
        self.outputs = self.root / "outputs"
        self.outputs.mkdir(exist_ok=True)
        self.pointer = self.outputs / "active.txt"
        if self.pointer.exists():
            self.session = self.pointer.read_text("utf8").strip()
            if not re.fullmatch(r"\d{4}-\d\d-\d\d(?:-\d+)?", self.session):
                raise ValueError("Invalid session name.")
            self.data = json.loads((self.folder / "session.json").read_text("utf8"))
            run = self.latest_run
            if run and run["status"] == "running":
                run["status"] = "paused"
                run["pause_requested"] = False
                if run["processed"] < run["limit_count"]:
                    self.data["studies"][run["queue"][run["processed"]]]["status"] = "pending"
            self.save(export=True)
        else:
            self.new_session(initial=True)

    @property
    def folder(self):
        return self.outputs / self.session

    @property
    def latest_run(self):
        runs = self.data["runs"]
        return runs[-1] if runs else None

    def busy(self):
        return self.thread is not None and self.thread.is_alive()

    def new_session(self, initial=False):
        with self.lock:
            if self.busy():
                raise ValueError("Pause the batch before starting over.")
            book, studies = load_inputs(self.root)
            if not initial:
                for study in studies.values():
                    study["values"] = dict.fromkeys(book["fields"], "")
            today = date.today().isoformat()
            suffix = 1
            while True:
                name = today if suffix == 1 else f"{today}-{suffix:02d}"
                try:
                    (self.outputs / name).mkdir()
                    break
                except FileExistsError:
                    suffix += 1
            self.session = name
            self.data = {"book":book, "studies":studies, "runs":[], "latest":None,
                         "model":"gpt-4.1", "batch_limit":10}
            self.save(export=True)
            atomic(self.pointer, name.encode())

    def csv_data(self):
        buffer = io.StringIO(newline="")
        fields = self.data["book"]["fields"]
        writer = csv.DictWriter(buffer, fieldnames=[*META, *fields])
        writer.writeheader()
        for s in self.data["studies"].values():
            writer.writerow(dict(zip(META, [s["id"],s["study"],s["title"],s["pdf"]])) | s["values"])
        return buffer.getvalue().encode("utf-8-sig")

    def save(self, export=False):
        atomic(self.folder / "session.json", json.dumps(self.data, ensure_ascii=False).encode())
        if export:
            atomic(self.folder / "DataExtractionSheet.csv", self.csv_data())

    def pdf(self, s):
        base = (self.root / "pdfs").resolve()
        path = (base / s["pdf"]).resolve()
        if path.parent != base:
            raise ValueError("PDF is outside the configured folder.")
        return path

    def study_list(self):
        return [{k:s[k] for k in ("id","study","title","status")} | {"pdf_available":self.pdf(s).is_file()}
                for s in self.data["studies"].values()]

    def snapshot(self):
        rows = self.data["studies"]
        summary = dict(Counter(s["status"] for s in rows.values()))
        run = self.latest_run
        public_run = self.public_run(run) if run else None
        latest = self.data["latest"]
        current = latest if self.busy() and latest and latest["status"] == "running" else None
        return {"summary":summary | {"total":len(rows)}, "settings":self.settings(),
                "readiness":{"reasons":[]}, "active_run":public_run,"latest":latest,"current":current}

    def public_run(self, run):
        return {k:run[k] for k in ("id","status","processed","extracted_count","failed_count","model",
                                    "started_at","limit_count","pause_requested","selected_ids")} | {
            "worker_alive":self.busy() and run is self.latest_run}

    def settings(self):
        return {"session":self.session,"instructions":str(self.root / "codebook.json"),
                "pdf_dir":str(self.root / "pdfs"),"output":str(self.folder / "DataExtractionSheet.csv"),
                "model":self.data["model"],"batch_limit":self.data["batch_limit"]}

    def start(self, ids, limit, model):
        with self.lock:
            if self.busy():
                raise ValueError("A batch is already running.")
            if self.request is live_request and not os.environ.get("OPENAI_API_KEY"):
                raise ValueError("Set OPENAI_API_KEY locally before starting live extraction.")
            rows = self.data["studies"]
            if not isinstance(ids, list) or not all(isinstance(i,str) for i in ids):
                raise ValueError("Invalid study selection.")
            selected = [i.lstrip("#") for i in ids]
            if len(set(selected)) != len(selected) or set(selected) - rows.keys():
                raise ValueError("Select unique studies from the worklist.")
            run = self.latest_run
            if run and run["status"] == "paused":
                if run["model"] != model or (selected and ["#"+i for i in selected] != run["selected_ids"]):
                    raise ValueError("Resume with the original selection and model.")
            else:
                queue = selected or sorted((i for i,s in rows.items() if s["status"] in ("pending","redo_queued")),
                                           key=lambda i:(rows[i]["status"] != "redo_queued",int(i)))[:limit]
                if not queue:
                    raise ValueError("Select at least one study.")
                run = {"id":len(self.data["runs"])+1,"queue":queue,"selected_ids":["#"+i for i in selected],
                       "processed":0,"extracted_count":0,"failed_count":0,"started_at":now(),
                       "model":model,"limit_count":len(queue),"checkpoint":{}}
                self.data["runs"].append(run)
            run.update(status="running",pause_requested=False)
            self.save()
            self.thread = threading.Thread(target=self.execute, args=(run,), daemon=True)
            self.thread.start()

    def stage(self, study, name):
        with self.lock:
            self.data["latest"] = {k:study[k] for k in ("id","study","status")} | {"stage":name}
            self.save()

    def execute(self, run):
        try:
            while run["processed"] < len(run["queue"]):
                with self.lock:
                    if run["pause_requested"]:
                        run["status"] = "paused"
                        return
                    s = self.data["studies"][run["queue"][run["processed"]]]
                    s["status"] = "running"
                try:
                    self.extract(run,s)
                except Exception as exc:
                    with self.lock:
                        code = getattr(exc, "status_code", None)
                        if code in (401,403,429) or isinstance(exc, (ImportError,ConnectionError)):
                            run["status"] = "paused"
                            s["status"] = "pending"
                            self.stage(s,"Check local API access and resume")
                            return
                        s["status"] = "failed"
                        s["error"] = "Check the PDF, model access and completeness of the extraction response."
                        run["failed_count"] += 1
                        self.data["latest"] = {k:s[k] for k in ("id","study","status")} | {"stage":"Stopped"}
                else:
                    with self.lock:
                        run["extracted_count"] += 1
                with self.lock:
                    run["checkpoint"] = {}
                    run["processed"] += 1
                    self.save(export=True)
            run["status"] = "completed"
        finally:
            with self.lock:
                if run["status"] == "running":
                    run["status"] = "paused"
                self.save()

    def extract(self, run, s):
        self.stage(s,"Checking the paper")
        pdf = self.pdf(s)
        if not pdf.is_file() or pdf.stat().st_size > 45*1024*1024:
            raise ValueError("Missing or oversized PDF.")
        signature = hashlib.sha256(pdf.read_bytes()).hexdigest()
        cp = run["checkpoint"]
        if cp.get("pdf_hash") != signature:
            cp.clear()
            cp["pdf_hash"] = signature
        book = self.data["book"]
        identity = {k:s[k] for k in ("id","study","title")}
        for role in "ABC":
            name = "agent_"+role.lower()
            if name in cp:
                continue
            self.stage(s,"Agent "+role)
            proposals = [cp["agent_a"],cp["agent_b"]] if role=="C" else None
            report = self.request(role,pdf,book,identity,run["model"],proposals)
            validate(report, book["fields"], role=="C")
            with self.lock:
                cp[name] = report
                self.save()
        self.stage(s,"Saving to CSV")
        with self.lock:
            values = s["values"].copy()
            reasons = []
            for key,field in cp["agent_c"]["fields"].items():
                if field["verification_status"] == "CONFIRMED":
                    value = field["verified_value"]
                    if values[key] and values[key] != value:
                        reasons.append(key+": existing value differs from the verified value.")
                    else:
                        values[key] = value
                elif field["verification_status"] != "NOT_REPORTED" or values[key]:
                    reasons.append(key+": "+field["explanation"] + (" Existing CSV value retained." if values[key] else ""))
            s.update(values=values, audits={k:copy.deepcopy(cp[k]) for k in ("agent_a","agent_b","agent_c")},
                     status="needs_review" if reasons else "written",notes=reasons,error="")
            self.data["latest"] = {k:s[k] for k in ("id","study","status")} | {"stage":"finished"}
