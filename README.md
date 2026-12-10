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
3. Choose the API model and key, then click **Start extraction**. This sends the selected papers to the OpenAI API and starts paid requests. A fresh extraction normally uses three requests per paper.
4. Open **Extraction progress** to follow the current paper. A green check beside **Saving to CSV** means saving finished. Use **Pause after study** to pause between papers. **Resume batch** continues the same selection with the original model.

<details>
<summary>See the batch dialog and extraction progress</summary>

![The batch dialog shows two selected studies and the model and key controls.](docs/figures/selected-batch.png)

![Extraction progress shows three studies extracted and a green check beside Saving to CSV for the last study.](docs/figures/extraction-progress.png)

</details>

### Check a result

Click a study name in **Included studies**. Open **Agent A and B comparison** to see the two proposals side by side. For Ribeiro 2022, compare the **Sample size** row with **Current asthma** to see exactly where the two extractions differ.

![Agent A and B comparison for Ribeiro 2022. The two agents report 1,240 and 1,000 for the sample size.](docs/figures/agent-comparison.png)

Open **Verification results** to see the value Agent C accepted, the supporting quotation, and a link to the PDF page. Supported fields can be saved while an unresolved field remains blank. If a new result conflicts with a populated CSV cell, the dashboard preserves the existing value and records the conflict for review.

![Verification results for Ribeiro 2022. The sample size is 1,000, with a quotation distinguishing invited pupils from complete respondents.](docs/figures/verification-results.png)

Use the **Needs review** filter to find papers that need attention. To request a fresh reading, check the study and start a batch, or open the study and choose **Redo extraction** to queue it. **Download CSV** exports the current sheet. **More → Workspace → Start over** creates a dated output folder for a new session and keeps the previous sheet and reports.

## Set up on Windows

From the repository folder, run the following commands with Python 3.11 or newer.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r config/requirements.txt
```

Before the first launch, prepare the review inputs.

| Input | What to prepare |
| --- | --- |
| Coding instructions | Place `AGENTS.md` and `PROJECT_OVERVIEW.md` in the project folder. Use the first for field definitions and coding decisions and the second for the review question and eligibility criteria. Each batch saves the instructions it starts with. |
| Study list | Save the starting sheet as `data/imported/DataExtractionSheet.csv`. Keep the configured extraction headers. Each study needs a Covidence ID in `Covidence #`, a short citation in `Study`, and the article title in `Title`. |
| Full texts | Place PDFs in `included study PDF/`. For automatic matching, use the article title as the PDF filename. Check the PDF link in **Included studies** before extraction. |

Double-click **Start Dashboard.cmd** to open the dashboard in your browser. Under **More → Workspace**, you can check the project rules, PDF folder, and active output sheet. To run a paid batch, select a local API key text file in the batch dialog or set `OPENAI_API_KEY` before launching.

## Adapt the dashboard to your review

Start with the information your review needs and define each field in the codebook. For example, an intervention review might record the comparison group, the outcome measure, and the follow-up time. Specify how to choose among multiple measures or time points when a paper reports more than one.

When you change the fields, update the Python field definitions, agent prompts, validation rules, and CSV headers to match. The relevant code is in `app/config.py`, `app/extraction/`, and `app/schema.py`.
