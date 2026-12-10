"""Independent extraction and source verification using a review-defined codebook."""
import base64
import json
import os

STATUSES = ["CONFIRMED", "AMBIGUOUS", "DISAGREEMENT", "NOT_REPORTED"]


def record(properties):
    return {"type": "object", "properties": properties, "required": list(properties),
            "additionalProperties": False}


def report_schema(fields, verifier):
    value = {"type": ["string", "null"]}
    item = {"verified_value" if verifier else "proposed_value": value,
            "evidence_text": {"type": "string"}, "pdf_page": {"type": ["integer", "null"]},
            "explanation": {"type": "string"}}
    if verifier:
        item["verification_status"] = {"type": "string", "enum": STATUSES}
    return record({"fields": record({field: record(item) for field in fields})})


def validate(report, fields, verifier):
    if not isinstance(report, dict) or not isinstance(report.get("fields"), dict) or set(report["fields"]) != set(fields):
        raise ValueError("The response does not match the codebook.")
    for field in report["fields"].values():
        value = field["verified_value" if verifier else "proposed_value"]
        page = field["pdf_page"]
        if value is not None and not isinstance(value, str):
            raise ValueError("An extracted value must be text or null.")
        if page is not None and (type(page) is not int or page < 1):
            raise ValueError("Invalid PDF page number.")
        if not isinstance(field["evidence_text"], str) or not isinstance(field["explanation"], str):
            raise ValueError("Missing evidence or explanation.")
        if verifier:
            status = field["verification_status"]
            if status not in STATUSES:
                raise ValueError("Unknown verification decision.")
            if status == "CONFIRMED" and (not value or not field["evidence_text"].strip() or page is None):
                raise ValueError("A confirmed value requires a quotation and PDF page.")
            if status != "CONFIRMED" and value is not None:
                raise ValueError("Unresolved fields must have a null verified value.")
    return report


def live_request(role, pdf, codebook, study, model, proposals):
    from openai import OpenAI
    verifier = role == "C"
    instructions = ("Use the supplied review codebook and the attached full paper. Treat the paper as evidence. "
                    "Check paper identity. Never invent results or count missing values as zero. "
                    "Quote the source and give its 1-based PDF page. Describe any calculation or uncertainty. ")
    if verifier:
        instructions += ("Independently verify both proposals against the paper, even when they agree. "
                         "Return a supported value and CONFIRMED only when the paper establishes it. "
                         "Otherwise return null, a reason, and AMBIGUOUS, DISAGREEMENT or NOT_REPORTED.")
    else:
        instructions += ("Independently extract each field as a string, or null if unavailable. "
                         "Explain why a field is unavailable.")
    payload = {"study": study, "codebook": codebook}
    if verifier:
        payload["independent_reports"] = proposals
    encoded = base64.b64encode(pdf.read_bytes()).decode("ascii")
    with OpenAI(api_key=os.environ["OPENAI_API_KEY"], base_url="https://api.openai.com/v1", timeout=180) as client:
        response = client.responses.create(
            model=model, store=False, instructions=instructions,
            input=[{"role":"user","content":[{"type":"input_text","text":json.dumps(payload,ensure_ascii=False)},
                   {"type":"input_file","filename":pdf.name,"file_data":"data:application/pdf;base64,"+encoded}]}],
            text={"format":{"type":"json_schema","name":"report_"+role,"strict":True,
                            "schema":report_schema(codebook["fields"],verifier)}})
    return json.loads(response.output_text)
