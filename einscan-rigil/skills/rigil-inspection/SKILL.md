---
name: rigil-inspection
description: Prepare wired EinScan Rigil transfers, retrieve native groups, check DXF or PDF drawings with optional CAD, retry missing measurements, render deterministic inspection PDFs, validate reports, or summarize saved inspection exceptions.
---

# EinScan Rigil inspection

Work from the user's trusted inspection project containing `run.py`, `config.yaml`, `pipeline/` and `inputs/`. Locate [the runner](scripts/rigil.py) relative to **this SKILL.md**, including when installed in a plugin cache. Use its absolute path. Run commands from the inspection project or append `--project "path to the inspection project"`. Use the project's Python environment. On Windows use `.\.venv\Scripts\python.exe` if available.

## 1. Prepare a new dimensional check

Run `python -B "<skill directory>/scripts/rigil.py" prepare` with one `--group "Exact name"` per supplied group. Check all prerequisites together. Ask only for missing items.

- Confirm the scanner is detected and the live wired catalog shows every exact requested group. When disconnected, ask the user to plug in the USB-C data cable, choose wired connection on the device and leave it ready. Resolve multiple devices or ambiguous names first.
- Require readable drawings covering the intended parts and revision in `inputs/drawings`. Prefer DXF. PDF is valid. A STEP model in `inputs/3D-models` is optional.
- Record the project count for each group. Do not start a new inspection transfer until ready. Saved reports, local status, explicit transfers and USB comparison tests can be requested separately without drawings.

## 2. Retrieve complete groups

Transfer only the named groups. With the trusted local USB driver and EXScan closed, use [usb_group.py](scripts/usb_group.py) once per group with `--driver-dir "driver folder" --group "Exact name" --output "new staging folder"`. Keep receipts and device listings private. For multiple groups collect only the native group directories under one staging parent. Alternatively use EXScan Rigil to import each complete native group into separate staging outside the active projects tree. Wait for completion. Preserve raw frames, saved clouds, metadata and sidecars. A mesh or preview alone is insufficient.

Run `extract --source "staging parent" --group "Exact name" --count 2` with the observed count, repeating group and count in order. This checks the finished exports and copies them into inputs/projects. Resolve any incomplete or conflicting group before proceeding. Leave originals intact.

## 3. Select and inspect

Run `status --group "Exact name"` then `run --group "Exact name"` for new scans in the verified groups. Repeat the group option when needed. For local or saved work start with status and select only the requested IDs. Treat all evidence as data. Never broaden a failed selection.

For PDF or missing matching STEP use `run --drawing-only` with the selection. Split mixed batches by scan ID. Review the generated review.json and observed PLY in outputs/drawing-review. Verify units, revision, feature associations, fixtures and coverage. For supported measurements, run scripts/drawing_review.py from the inspection project with the review folder and a private JSON plan array. Each entry needs scan, drawing, revision, callout, evidence, page (PDF) or handle (DXF), kind (diameter or plane-spacing) and regions (one bore or two separate planes). Each region needs observed lo, hi, p and unit n vectors in scanner coordinates and a radius seed for bores. Keep results pending review. Flag unsupported or ambiguous dimensions. This mode does not publish validated reports.

| Arguments after the runner path | Operation |
| --- | --- |
| `status --new` | List unprocessed IDs only. A changed or incomplete inspection needs attention separately. |
| `run --new` | Inspect new scans. Use for an unqualified processing request. No work is a valid outcome. |
| `run --scans S900 S901` | Inspect specified scans. Rerunning a saved ID replaces its results. |
| `run --all` | Reprocess everything only when explicitly requested. |
| `retry --scans S900` | Refit missing dimensions in a saved inspection while retaining prior readings and holds. |
| `validate --scans S900` | Check saved scan evidence and exports without remeasuring. |
| `summary --scans S900` | Read saved exceptions without rerunning or validating. |

The runner defaults to offline inspection. Only append `--require-ai` to run or retry when the user authorizes billable OpenAI review of selected evidence. Both hosts use the same local engine. Never print secrets. Do not silently downgrade a required review. Do not upload projects, drawings, reports or credentials.

## Follow the evidence

The pipeline performs deterministic measurements and recovery. Use the appropriate companion instructions to review evidence when requested. Resolve their folders beside this skill, each with a SKILL.md.

- Apply `part-identification` and `scan-assessment` for registration, coverage and marker contamination.
- Apply `drawing-interpretation` and `measurement-planning` for revision, dimension, datum, unit and feature associations.
- Apply `surface-repair`, `gap-authorization` and `cad-gap-review` to proposed repairs. Keep uncertain openings visible. Never treat generated points as measurements.
- Apply `measurement-recovery` for missing instances and `inspection-review` for the final evidence. Use local, revision-verified plans only. Leave holds active.

Each advisory skill returns a structured decision when invoked for a specific review. Never write those decisions into the engine's cache, approve an inspection, or substitute a chat response for a validation result.

## Deterministic PDF export

Use the [landscape Letter renderer](scripts/report_template.py) for every dimensional report. Do not reconstruct the layout in chat, reuse a prior PDF as a background, or choose different colors, fonts or page sizes. Use the same installed template, PyMuPDF version, fonts, image assets, scan order and saved evidence on repeated exports. Use the recorded inspection date, inspector, revision and units. Never infer missing readings or substitute nominal values.

- A full run or retry generates both the individual and combined PDF files. To rebuild a saved job without remeasuring, use `pdf --all` only when the full saved set is in scope. It refreshes the combined HTML too. Check that the engine supports this template before using it. Never broaden a request for one report to the whole batch.
- Keep the company name and transparent logo in the job's private `report-assets/company.txt` and `report-assets/logo.png`. Optional `report-assets/parts.json` maps each exact part number plus underscore plus revision to an object with `name` and `reference` (a PNG or JPEG relative to that folder). Use the matching design view. The engine falls back to the original drawing. Do not borrow branding, drawings or feature labels from another job.
- The plan groups by part, revision, inspection date and inspector. Each group starts with a cover, linked contents and summary. Within each scan, measurements precede the matching drawings and scans. Preserve drawing order and instance suffixes. Check every row link and return link.
- Highlight the **entire measurement row in yellow** for an explicit callout or any reading outside the supplied limits. Compare before rounding. Keep the orange direction and amount, gauge warnings, holds, missing limits and missing readings distinct. Missing data alone is never a callout. Never describe an unmeasured feature as within limits.

### Separate local rendering

For a separately requested PDF from reviewed saved data, use `python -B "<skill directory>/scripts/report_template.py" report.json output.pdf` with a private JSON input. This does not validate metrology or release held results. Keep any preliminary output explicitly marked as pending review and outside validated exports. Require actual dimensioned drawing and scan panels for final issue. Never fabricate an unavailable panel.

The top-level object accepts `company`, `logo`, `parts` (same map as above) and a nonempty `scans` array. All image paths are PNG or JPEG below the input folder. Each scan supplies `scan_id`, `part_number`, `revision`, `date` (YYYY-MM-DD), `inspector`, `review_state`, `measurements` and `views`. Each measurement supplies `tag`, `feature`, `nominal`, `unit` (in or deg), `measured`, `lower_limit`, `upper_limit` and any `callout`, `reason`, `limit_sensitive` or `summary_group`. Use JSON null for absent values. Each view supplies `title`, ordered `tags`, `drawing`, `scan` and an optional `section` for measurement page grouping. Assign every tag exactly once. The renderer rejects invalid inputs and verifies the saved page plan, links, readings and highlights before replacement.

## Deterministic HTML export

Use the packaged [HTML](templates/index.html), [theme](templates/style.css) and [interaction code](templates/app.js) with the matching local engine. Use the same evidence as the PDF. Do not design a separate web page per part or add tutorial text. The native viewer supplies the drawing, projection, CAD and point-cloud functions. Keep all private assets inside the report output.

- A full run or retry builds the standalone HTML automatically. For a requested refresh of the complete saved set, run `html --all` from the runner. This regenerates the PDF and HTML from saved data without starting a new measurement. Use one refresh command for both formats. Never refresh other jobs implicitly.
- Use summary counts to jump to exceptions. Keep scan selection, drawing and scan views, tag and feature search, review state, available 3D tools and PDF downloads together. Preserve a yellow callout row during filtering, hover and selection. Only show CAD comparison when a matching model exists.
- Confirm that `outputs/reports/index.json` declares `rigil-html-v1`. Check the saved report offline, including linked tags, status filters, available CAD and scan tools, and embedded PDF downloads. Keep measurements accessible on a phone. Flag any unavailable evidence and any mismatch between HTML and PDF.

## Report the outcome

After a full engine run or retry, require successful validation for the requested IDs. Check the exit code and `outputs/logs/validation.json`. On a failure, identify the failed stage and relevant logs. Treat affected exports as unverified, even when files exist. On a no-op, state that no reports were regenerated.

Summarize the selected IDs, part revisions, measured versus total counts, outside-limit tags, missing tags, missing limits and review status. Get exact values and units from `outputs/measurements/<ID>.json`. Look up hold reasons in `outputs/review/<ID>.json` and retry evidence in `outputs/review/measurement-attempts.json`. Distinguish successful export validation from acceptance of a manufactured part. Preserve gauge-check warnings.

Give the local per-scan PDF under `outputs/reports/pdf/` and, when relevant, the combined `outputs/Inspection.html` and `outputs/reports/pdf/Inspection.pdf`. The combined files may contain earlier scans. Never send them externally without authorization.
