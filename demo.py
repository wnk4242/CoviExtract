"""Generate a fictional survey workspace and deterministic responses without network access."""
import csv
import json
from pathlib import Path

SURVEYS = [
    ("901","Alves 2019","Asthma among pupils in coastal primary schools",960,820,54),
    ("902","Ribeiro 2022","Current asthma in the Santa Aurora school survey",1240,1000,86),
    ("903","Costa 2024","Childhood asthma in rural school districts",780,635,48),
    ("904","Moraes 2020","Asthma prevalence in a municipal school network",1140,905,70),
    ("905","Silva 2021","Respiratory health among pupils in northern districts",990,850,66),
    ("906","Pinto 2023","A school census of childhood asthma",1440,1200,99),
]
FIELDS = {"Case ascertainment":"How the survey identified children with current asthma.",
          "Sample size":"Number of pupils with complete responses to the asthma questions.",
          "Current asthma":"Number of respondents with both a previous diagnosis and current asthma."}


def pdf_document(lines):
    def escape(text):
        return text.replace("\\","\\\\").replace("(","\\(").replace(")","\\)")
    stream = ("BT /F1 11 Tf 40 740 Td 17 TL " +
              " ".join("("+escape(line)+") Tj T*" for line in lines) + " ET").encode("ascii")
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
               b"<< /Length "+str(len(stream)).encode()+b" >>\nstream\n"+stream+b"\nendstream",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    data = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i,obj in enumerate(objects,1):
        offsets.append(len(data))
        data.extend(f"{i} 0 obj\n".encode()+obj+b"\nendobj\n")
    start = len(data)
    data.extend(b"xref\n0 6\n0000000000 65535 f \n")
    for pos in offsets:
        data.extend(f"{pos:010} 00000 n \n".encode())
    data.extend(f"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n".encode())
    return bytes(data)


def evidence(row):
    return ["Parents reported a previous diagnosis by a doctor and whether the child still had asthma.",
            f"Of {row[3]} pupils invited, {row[4]} had complete parental responses.",
            f"Table 2: {row[5]} respondents had current asthma."]


def create(root):
    root = Path(root)
    if (root / "codebook.json").exists():
        return
    if root.exists() and any(root.iterdir()):
        raise ValueError("Use an empty directory for the generated demonstration.")
    (root/"pdfs").mkdir(parents=True,exist_ok=True)
    with (root/"studies.csv").open("w",newline="",encoding="utf8") as f:
        writer=csv.writer(f)
        writer.writerow(["Covidence #","Study","Title","PDF"])
        for row in SURVEYS:
            ident,study,title=row[:3]
            writer.writerow(["#"+ident, study,title,ident+".pdf"])
            (root/"pdfs"/(ident+".pdf")).write_bytes(pdf_document(
                ["Fictional example for a software demonstration.",study,title,*evidence(row)]))
    (root/"codebook.json").write_text(json.dumps({"instructions":"Extract current asthma among respondents.",
                                                  "fields":FIELDS},indent=2),encoding="utf8")


def offline_request(role,pdf,book,study,model,proposals):
    row=next(r for r in SURVEYS if "#"+r[0]==study["id"])
    answers=["Parent questionnaire",str(row[3] if role=="A" and row[0]=="902" else row[4]),str(row[5])]
    fields={}
    for name,value,quote in zip(FIELDS,answers,evidence(row)):
        field={"evidence_text":quote,"pdf_page":1,"explanation":"Fictional demonstration response."}
        if role=="C":
            field.update(verified_value=value,verification_status="CONFIRMED")
        else:
            field["proposed_value"]=value
        fields[name]=field
    return {"fields":fields}
