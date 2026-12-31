---
name: rigil-inspection
description: Prepare wired EinScan Rigil transfers, inspect scans against DXF or PDF drawings, reconstruct as-built CAD from observed geometry, recover supported dimensions, generate deterministic industrial PDF and offline HTML reports, and review inspection exceptions.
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

For PDF or missing matching STEP use `run --drawing-only` with the selection. Split mixed batches by scan ID. Review the generated review.json and observed PLY in outputs/drawing-review. Verify units, revision, feature associations, fixtures and coverage. For supported direct checks, run scripts/drawing_review.py from the inspection project with the review folder and a private JSON plan array. Each entry needs scan, drawing, revision, callout, evidence, page (PDF) or handle (DXF), kind (diameter or plane-spacing) and regions (one bore or two separate planes). Each region needs observed lo, hi, p and unit n vectors in scanner coordinates and a radius seed for bores. Keep results pending review. Continue to as-built reconstruction before reporting. Drawing-only mode does not publish validated reports.

## 4. Reconstruct as-built CAD and recover dimensions

For every new dimensional inspection and requested recovery, follow the [reconstruction procedure](references/reconstruction.md). Do this even when the user provides no CAD. For a report-only refresh or review of saved results, preserve the existing readings unless remeasurement was requested.

1. Interpret the drawings as the design reference. Build the actual part from registered scan evidence. Use the drawing to identify surfaces, datums, sections, directions and intended relationships. Fit actual sizes, positions and angles independently, including features intended to be identical or parallel.
2. Prepare the private feature plan yourself. Run `reconstruct --source REVIEW_FOLDER --job PLAN.json --output NEW_MODEL_FOLDER --project PROJECT` with the runner. Inspect fitted CAD faces and residuals. Complete the measured feature model and construct supported profiles or solids as needed. Keep generated CAD outside reference inputs. Never measure from repaired points, guessed closures or a drawing-sized copy of the part.
3. Preserve valid direct readings. For each remaining location, derive the requested dimension from traceable fitted geometry where the necessary surfaces and datums are sufficiently constrained. Examples include distances between fitted axes and angles between fitted faces. Check the actual station, independent refits, withheld points and plausible alternative solutions. If unseen geometry can change the answer, leave that location null with a private reason. Never infer a hidden side from nominal thickness, symmetry or a different instance.
4. Bind only reviewed recoveries into the report and keep the source, fit evidence and model private. Retain gauge warnings and engineering holds. For a full engine run, preserve its validation records separately from the supplemental CAD results.

| Arguments after the runner path | Operation |
| --- | --- |
| `status --new` | List unprocessed IDs only. A changed or incomplete inspection needs attention separately. |
| `run --new` | Inspect new scans. Use for an unqualified processing request. No work is a valid outcome. |
| `run --scans S900 S901` | Inspect specified scans. Rerunning a saved ID replaces its results. |
| `run --all` | Reprocess everything only when explicitly requested. |
| `retry --scans S900` | Refit missing dimensions in a saved inspection while retaining prior readings and holds. |
| `reconstruct --source REVIEW_FOLDER --job PLAN.json --output NEW_MODEL_FOLDER` | Fit measured CAD surfaces, write a private STEP when supported, and evaluate recovered locations without modifying engine results. |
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

## Build the dimensional check report

For every new dimensional check, report request or report refresh, follow the [industrial master and evidence contract](templates/industrial/rules.md). Use the project environment and the [runner](scripts/rigil.py) from this skill. The report action also works independently from a trusted Python environment with PyMuPDF. Use the same template for all parts. Keep the job's data outside the plugin.

**Generalization rule.** Never add a drawing number, feature name, project identity, scan selector, reading, camera, region, coordinate, tag count or customer-specific branch to the production template to make one job fit. Resolve these through the private manifest and measured evidence. The synthetic example stays out of the renderer's imports. For every change, also test unrelated identifiers, new component and location counts, asymmetric or missing limits and incomplete coverage.

1. Select one inspection and its applicable drawings. For scan-and-drawings work, use the observed reconstruction and the as-built CAD review above. For a saved job, reuse only the selected, reviewed evidence. Verify source, units, revision, drawing order, repeated positions, limits and hidden faces. Preserve any unresolved holds.
2. Create the private job manifest and panel assets yourself from the evidence. Build one component per drawing group. Include every applicable dimension. Record a null at each unsupported position. Annotate the actual drawing and scan projections with the same linked tags and location numbers. For the worked synthetic example run `python -B "<skill directory>/scripts/industrial_example.py" "<new example directory>"`. Never import the example or a previous report as measurement evidence.
3. Run `python -B "<skill directory>/scripts/rigil.py" report --job "<private job directory>/job.json" --output "<new report directory>"`. This generates a landscape Letter PDF and a standalone HTML viewer from one display model. It returns both SHA-256 hashes and preserves existing outputs. Do not edit an exported file by hand. Correct the source manifest, then rebuild the pair.
4. Check every page, tag link, callout, missing position and signed deviation against the source. Test the viewer offline at phone and desktop widths, including its PDF download. Keep raw observations and the method record separate. Communicate gauge warnings and evidence limitations to the user. Rendering does not authorize release.

The native engine may also produce its own validation exports during run or retry. Its `pdf --all` and `html --all` commands refresh the full legacy batch only when explicitly requested. These operations do not generate the industrial pair. For a report request always finish with the industrial export above. Never widen the requested scope or replace an engine validation artifact.

## Report the outcome

After a full engine run or retry, require successful validation for the requested IDs. Check the exit code and `outputs/logs/validation.json`. On a failure, identify the failed stage and relevant logs. Treat affected exports as unverified, even when files exist. On a no-op, state that no reports were regenerated.

Summarize the selected IDs, part revisions, measured versus total counts, outside-limit tags, missing tags, missing limits and review status. Get exact values and units from `outputs/measurements/<ID>.json`. Look up hold reasons in `outputs/review/<ID>.json` and retry evidence in `outputs/review/measurement-attempts.json`. Distinguish successful export validation from acceptance of a manufactured part. Preserve gauge-check warnings.

For guided work and supplemental CAD checks, reconcile direct, recovered and unmeasured locations against the private evidence and final display values. Explain material coverage gaps, fit limitations and gauge checks separately. Never describe a supplemental result as engine-validated.

Return the selected industrial PDF and HTML together unless the user asks for one format. Treat additional engine exports and logs as private. Never send them externally without authorization.
