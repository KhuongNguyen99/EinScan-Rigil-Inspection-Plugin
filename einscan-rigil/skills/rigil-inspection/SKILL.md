---
name: rigil-inspection
description: Prepare wired EinScan Rigil transfers, retrieve native groups, check DXF or PDF drawings with optional CAD, retry missing measurements, validate reports, or summarize saved inspection exceptions.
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

## Report the outcome

After a full engine run or retry, require successful validation for the requested IDs. Check the exit code and `outputs/logs/validation.json`. On a failure, identify the failed stage and relevant logs. Treat affected exports as unverified, even when files exist. On a no-op, state that no reports were regenerated.

Summarize the selected IDs, part revisions, measured versus total counts, outside-limit tags, missing tags, missing limits and review status. Get exact values and units from `outputs/measurements/<ID>.json`. Look up hold reasons in `outputs/review/<ID>.json` and retry evidence in `outputs/review/measurement-attempts.json`. Distinguish successful export validation from acceptance of a manufactured part. Preserve gauge-check warnings.

Give the local per-scan PDF under `outputs/reports/pdf/` and, when relevant, the combined `outputs/Inspection.html` and `outputs/reports/pdf/Inspection.pdf`. The combined files may contain earlier scans. Never send them externally without authorization.
