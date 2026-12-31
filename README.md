# EinScan Rigil Inspection

Use Claude Code or Codex to inspect transferred Rigil scans in an existing **EinScan Rigil Automate** project. The main skill selects scans, runs the local Python pipeline, validates the reports and summarizes exceptions. Nine companion skills review the evidence.

> **Required locally** — A working inspection project with `run.py`, `pipeline/`, `config.yaml`, the engine's own `skills/` resources, native fusion library and Python environment. The plugin is an adapter. It does not include the metrology engine, scanner drivers, project files, part-specific measurement plans or customer data.

## Install

Clone this plugin repository separately from your inspection data. Run the applicable commands **from the root of the cloned plugin repository**. Keep the clone in place for local updates.

### Codex

```sh
codex plugin marketplace add .
codex plugin add einscan-rigil@rigil-local
codex plugin list --marketplace rigil-local
```

Open the inspection project in Codex and ask `$rigil-inspection Which scans are new?`

### Claude Code

```sh
claude plugin marketplace add .
claude plugin install einscan-rigil@rigil-local
```

Open the inspection project and use `/einscan-rigil:rigil-inspection`. To try the plugin for one session, start Claude Code from the inspection project with `claude --plugin-dir "/absolute/path/to/einscan-rigil"`. Use the plugin directory that contains `plugin.json`.

## Inspect a batch

1. Ask the agent to prepare a check. Provide exact scanner group names and matching drawings in `inputs/drawings/` (DXF preferred, PDF accepted). CAD is optional. Connect the Rigil via USB-C, select wired mode and verify the live catalog.
2. Once ready, the agent retrieves each full native group, checks the project counts and verifies copies by SHA-256. The runner uses `prepare --group "Example"`, then after transfer `extract --source "staging parent" --group "Example" --count 2`. Replace the sample count with the number on the scanner.
3. Use `run --group "Example"` for new scans. Matching DXF and STEP enable the full pipeline. For PDF or absent CAD use `--drawing-only` for guided checks with observed points. These require feature review and remain pending.
4. Review missing readings, holds, measurements outside drawing limits and dimensions with missing limits before disposition. File validation alone cannot establish part acceptance.

The main skill calls the project environment automatically where available. With Python 3.11 or newer, you can also use the runner directly from this clone. Replace the project path with the trusted inspection directory.

```sh
python -B einscan-rigil/skills/rigil-inspection/scripts/rigil.py status --project "/path/to/inspection"
python -B einscan-rigil/skills/rigil-inspection/scripts/rigil.py run --new --project "/path/to/inspection"
```

| Action | Behavior |
| --- | --- |
| `status` | Read the inventory and compare saved source fingerprints and recorded references. New IDs are provisional until preflight. |
| `run --new` | Preflight new projects, process them and validate the selected exports. This is the default scope for `run`. |
| `run --scans S900` | Reprocess the specified ID, replacing that inspection. Use `--all` only for a deliberate full batch. |
| `retry --scans S900` | Retry blanks using observed geometry. Keep previous readings and engineering holds. |
| `validate --scans S900` | Run the engine's consistency checks for the selected report. |
| `summary --scans S900` | Read the saved measurement counts and exception tags. Omit the IDs to summarize all saved scans. |

The example ID is fictional. Changed, incomplete and blocked projects appear separately. Correct the cause before publishing a combined report that would include stale data. Keep one inspection running at a time. Check the exit status and `outputs/logs/` on failure. The engine may have written files before validation failed.

## Read or compare one native group

Run the following from the clone with the Windows project environment, EXScan closed and one wired scanner. The trusted local driver folder must contain rigil_protocol.py, rigil_winusb_transport.py and their dependencies. The driver and private data stay outside the plugin.

```sh
python -B einscan-rigil/skills/rigil-inspection/scripts/usb_group.py --driver-dir "driver folder" --group "Example" --output "new staging folder"
```

Add `--reference "EXScan group folder"` to compare all paths, sizes and SHA-256 hashes. Exit 1 with comparison.json indicates differences. Without a completed report, check the error. If a directory response is unsupported, reference-assisted mode can request individual files by name and labels the result accordingly. Use `--compare-only "downloaded group"` with reference and a new output directory for offline comparisons.

## Reports and privacy

Each successfully validated full inspection batch generates `outputs/Inspection.html`, `outputs/reports/pdf/Inspection.pdf` and a separate PDF per scan in the same PDF folder. Combined exports include previously processed projects. Measurement records, review evidence and validation logs stay in the inspection project's `outputs/` directory.

The runner passes `--no-ai` to the inspection pipeline by default. An offline batch can remain pending review. An explicitly requested `--require-ai` run or retry uses the project's configured, billable OpenAI review, including selected engineering evidence. The host assistant may also receive the command outputs it reads. Keep sensitive inputs, reports, configuration and credentials outside this repository.

## Companion skills

| Stage | Skills |
| --- | --- |
| Match and assess | `part-identification`, `scan-assessment` |
| Interpret and plan | `drawing-interpretation`, `measurement-planning` |
| Evaluate proposed repairs | `surface-repair`, `gap-authorization`, `cad-gap-review` |
| Recover and review | `measurement-recovery`, `inspection-review` |

The companion skills produce advisory decisions from supplied evidence. The engine retains control of numeric results, holds and tolerances. Revision-specific geometry and approved mappings remain in the local engine.

## Reference PDF layout

Use the [report workflow and input contract](einscan-rigil/skills/rigil-inspection/SKILL.md#deterministic-pdf-export) with the [template](einscan-rigil/skills/rigil-inspection/scripts/report_template.py). The format includes a landscape Letter cover, linked contents, an inspection summary, measurements with full-width yellow callouts and linked drawing and scan panels. The engine and standalone renderer use the same layout. The engine needs the matching PDF adapter for native geometry and export validation.

Use Python 3.11 and PyMuPDF 1.27.2.3. Windows uses the locally installed Segoe UI, Calibri and Arial families. Hosts missing those fonts use Helvetica. Identical output bytes require the same renderer, dependencies, fonts, inputs, order and images. A synthetic example is available as `example()` in [the report tests](tests/test_report.py). Keep all actual job JSON, logos, reference images and generated reports outside this repository.

## Standalone HTML reference

The [viewer templates](einscan-rigil/skills/rigil-inspection/templates) define the HTML structure, responsive theme and navigation. They work with the matching local viewer modules and portable exporter. Use the [workflow](einscan-rigil/skills/rigil-inspection/SKILL.md#deterministic-html-export) to render a complete report. The template folder alone contains no inspection data. The standalone file includes local evidence, CAD where available and the job PDFs. Keep it private.

## Verify the package

Run `python -B -m unittest discover -s tests` from this directory. Tests use synthetic data and require no scanner, API key or project files. For a live check, use a copy of the inspection project with a separate output directory and run the offline workflow above.
