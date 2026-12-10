"""Offline release tests. No credential or network service is needed."""
import csv
import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from dashboard import make_server
from demo import create, offline_request
from extraction import report_schema, validate
from workspace import Workspace


class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        create(self.root)
        self.w=Workspace(self.root,offline_request)

    def run_batch(self,ids=None,limit=2):
        self.w.start(ids or [],limit,"offline-model")
        self.w.thread.join(10)
        self.assertFalse(self.w.busy())

    def test_independent_reports_and_exact_selection(self):
        self.run_batch(["#902"],99)
        run=self.w.latest_run
        self.assertEqual((run["processed"],run["limit_count"],run["extracted_count"]),(1,1,1))
        study=self.w.data["studies"]["902"]
        self.assertEqual(study["values"]["Sample size"],"1000")
        self.assertEqual(study["audits"]["agent_a"]["fields"]["Sample size"]["proposed_value"],"1240")
        self.assertEqual(study["audits"]["agent_b"]["fields"]["Sample size"]["proposed_value"],"1000")
        self.assertEqual(self.w.data["studies"]["901"]["status"],"pending")
        rows=list(csv.DictReader(self.w.csv_data().decode("utf-8-sig").splitlines()))
        self.assertEqual(rows[1]["Current asthma"],"86")
        self.assertEqual(self.w.pdf(study).read_bytes()[:5],b"%PDF-")

    def test_default_order_pause_resume_and_new_folder(self):
        calls=[]
        def requester(role,*args):
            calls.append(role)
            if len(calls)==1:
                self.w.latest_run["pause_requested"]=True
            return offline_request(role,*args)
        self.w.request=requester
        self.run_batch()
        self.assertEqual(self.w.latest_run["status"],"paused")
        self.assertEqual(calls,["A","B","C"])
        self.run_batch()
        self.assertEqual(self.w.latest_run["queue"],["901","902"])
        first=self.w.folder
        content=(first/"DataExtractionSheet.csv").read_bytes()
        self.w.new_session()
        self.assertNotEqual(first,self.w.folder)
        self.assertEqual((first/"DataExtractionSheet.csv").read_bytes(),content)
        self.assertTrue(all(s["status"]=="pending" for s in self.w.data["studies"].values()))

    def test_unrelated_codebook_and_conflicting_values(self):
        book={"instructions":"Use the final assessment.","fields":{"Follow-up":"Time after treatment"}}
        (self.root/"codebook.json").write_text(json.dumps(book),"utf8")
        self.w.new_session()
        self.w.data["studies"]["901"]["values"]["Follow-up"]="6 weeks"
        roles=[]
        def requester(role,pdf,codebook,study,model,proposals):
            roles.append(role)
            self.assertEqual(codebook,book)
            if role=="C":
                self.assertEqual(len(proposals),2)
                result={"verified_value":"12 weeks","verification_status":"CONFIRMED"}
            else:
                self.assertIsNone(proposals)
                result={"proposed_value":"12 weeks"}
            self.assertNotIn("values",study)
            return {"fields":{"Follow-up":result | {"evidence_text":"Follow-up was at 12 weeks.","pdf_page":1,"explanation":""}}}
        self.w.request=requester
        self.run_batch(["#901"])
        self.assertEqual(roles,["A","B","C"])
        s=self.w.data["studies"]["901"]
        self.assertEqual((s["status"],s["values"]["Follow-up"]),("needs_review","6 weeks"))
        self.assertTrue(s["notes"])
        self.assertEqual(set(report_schema(book["fields"],False)["properties"]["fields"]["properties"]),{"Follow-up"})

    def test_invalid_and_unresolved_reports(self):
        field={"verified_value":None,"verification_status":"AMBIGUOUS","evidence_text":"","pdf_page":None,
               "explanation":"Two follow-up times were given."}
        report={"fields":{"Follow-up":field}}
        validate(report,["Follow-up"],True)
        field["verification_status"]="CONFIRMED"
        with self.assertRaises(ValueError):
            validate(report,["Follow-up"],True)
        with self.assertRaises(ValueError):
            self.w.start(["#99"],1,"model")

    def test_loopback_ui_routes_and_csrf(self):
        server=make_server(self.w,0,True)
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        def close():
            server.shutdown()
            server.server_close()
            thread.join()
        self.addCleanup(close)
        base=f"http://127.0.0.1:{server.server_port}"
        for path in ("/","/app.js","/style.css","/api/studies","/api/state","/api/pdf/902","/api/export"):
            with urlopen(base+path,timeout=5) as response:
                self.assertEqual(response.status,200)
        body=json.dumps({"selected_ids":["#902"],"limit":1,"model":"offline","session":self.w.session}).encode()
        req=Request(base+"/api/run",data=body,headers={"Content-Type":"application/json"})
        with self.assertRaises(HTTPError) as err:
            urlopen(req)
        self.assertEqual(err.exception.code,403)
        req.add_header("X-Dashboard-Token",server.token)
        with urlopen(req) as response:
            self.assertEqual(response.status,200)
        self.w.thread.join()
        with urlopen(base+"/api/studies/902") as response:
            self.assertIn("agent_c",json.load(response)["audits"])


if __name__=="__main__":
    unittest.main()
