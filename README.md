# Systematic Review Data Extraction Dashboard

A Python dashboard for extracting and verifying data from full-text papers in systematic reviews and meta-analyses.

## Background and purpose

The **Study Extraction Dashboard** is a data extraction tool that uses multiple AI agents for systematic reviews and meta-analyses. Two agents independently extract data from each full-text paper using the reviewer’s codebook. A third checks both extractions against the paper and flags unresolved discrepancies for the reviewer.

## How extraction works

All three agents use the same selected OpenAI model. Agents A and B each receive the full paper and the coding instructions. They work independently, without seeing each other’s answers or existing spreadsheet values. Each proposes a value and records the supporting text, page, and any calculation needed. Agent C checks both reports against the paper, including cases where A and B agree.

## Walkthrough: childhood asthma prevalence

This fictional review illustrates how to select papers, run a batch, and verify a result. The six study records, quotations, and results were created for the demonstration. The fields shown in the screenshots come from the example codebook.

![The Included studies tab for the fictional Childhood Asthma review, with two school surveys selected.](docs/figures/included-studies.png)

In the fictional Santa Aurora school survey (Ribeiro 2022), researchers invited **1,240 pupils**. Parents of **1,000** provided complete answers to the asthma questions. The survey classified children as having current asthma if a parent reported both a previous diagnosis by a doctor and that the child still had asthma. **86 children** met that definition. Another 37 had a past diagnosis only.

Both extractors found the 86 cases. Agent A used the number invited as the denominator. Agent B used the number with complete responses. Agent C checked Table 2 and verified **86 of 1,000 (8.6%)** as the prevalence among respondents. Using all 1,240 invited pupils would give 6.9% and would treat the 240 missing responses as if they were negative.

### Run a batch

1. Open **Included studies** and check the papers you want to extract. Your selection carries across searches and filters.
2. Click **Start batch**. If two studies are checked, **Studies in this batch** is fixed at two, and only those two studies run. If nothing is checked, choose a batch size. The dashboard takes queued re-extractions first, then waiting studies in Covidence ID order.
3. For a live review, choose the API model and click **Start extraction**. The public version reads your own key from the local environment. It sends the selected papers to the OpenAI API and starts paid requests. The offline demo uses simulated responses. A fresh extraction normally uses three requests per paper.
4. Open **Extraction progress** to follow the current paper. A green check beside **Saving to CSV** means saving finished. Use **Pause after study** to pause between papers. **Resume batch** continues the same selection with the original model.

<details>
<summary>See the batch dialog and extraction progress</summary>

![The batch dialog shows two selected studies. The public release uses an environment variable for live API access.](docs/figures/selected-batch.png)

![Extraction progress shows three studies extracted and a green check beside Saving to CSV for the last study.](docs/figures/extraction-progress.png)

</details>

### Check a result

Click a study name in **Included studies**. Open **Agent A and B comparison** to see the two proposals side by side. For Ribeiro 2022, compare the **Sample size** row with **Current asthma** to see exactly where the two extractions differ.

![Agent A and B comparison for Ribeiro 2022. The two agents report 1,240 and 1,000 for the sample size.](docs/figures/agent-comparison.png)

Open **Verification results** to see the value Agent C accepted, the supporting quotation, and a link to the PDF page. Supported fields can be saved while an unresolved field remains blank. If a new result conflicts with a populated CSV cell, the dashboard preserves the existing value and records the conflict for review.

![Verification results for Ribeiro 2022. The sample size is 1,000, with a quotation distinguishing invited pupils from complete respondents.](docs/figures/verification-results.png)

Use the **Needs review** filter to find papers that need attention. To request a fresh reading, check the study and start a batch, or open the study and choose **Redo extraction** to queue it. **Download CSV** exports the current sheet. **More → Workspace → Start over** creates a dated output folder for a new session and keeps the previous sheet and reports.

## Try the offline demo

With Python 3.11 or newer, run this from the repository folder, or double-click **Start Dashboard.cmd** on Windows.

```shell
python dashboard.py --demo
```

Open the localhost address printed in the terminal. The demo generates fictional PDFs and a sample worklist under `~/.systematic-review-dashboard/offline-demo/`. You can select studies, run batches, compare reports, open the PDFs, export results and start a dated session without a key or network connection. The screenshots illustrate the fuller example codebook. The runnable demo focuses on the case definition, denominator and case count.

## Use your own review

Create a separate workspace folder with these inputs:

| File | Contents |
| --- | --- |
| `codebook.json` | A JSON object containing your review instructions and a mapping from field names to coding instructions. |
| `studies.csv` | One row per study, with the headers `Covidence #,Study,Title,PDF`. Use a unique numeric ID, short citation, title and PDF filename. Additional columns matching your codebook can supply existing values to preserve during verification. |
| `pdfs/` | The full-text PDFs named in the CSV. |

For example, an intervention review might begin with this codebook:

```json
{
  "instructions": "Use the primary comparison at the prespecified follow-up.",
  "fields": {
    "Comparison group": "Describe the comparison condition.",
    "Follow-up": "Record the follow-up time for the primary outcome.",
    "Outcome measure": "Record the instrument used for the primary outcome."
  }
}
```

Install the optional live-extraction dependency in a virtual environment. Set `OPENAI_API_KEY` in your local environment using your own credential. Keep the workspace and credential outside the Git repository.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe dashboard.py --workspace "C:\Reviews\MyReview"
```

The dashboard listens on `127.0.0.1`. The three agent calls use the model chosen in the batch dialog. Each session keeps its original codebook, worklist, reports, and extraction CSV under `outputs/<date>/` in the workspace. Edit your input files and use **More → Workspace → Start over** to apply the changes in a new session. The first session preserves supplied extraction values; starting over clears the extraction fields in the new session. **Download CSV** exports one row per study. The session data is authoritative; use exported copies for external editing.

## Run the checks

```shell
python -B -m unittest -v test_dashboard
```

The tests run in temporary workspaces using simulated responses. They do not read a local API key or send papers to an external service.
