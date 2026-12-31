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
4. Reconstruct as-built CAD and recover supported dimensions. Review missing readings, holds, measurements outside drawing limits and dimensions with missing limits before disposition. File validation alone cannot establish part acceptance.
5. Follow the industrial master below to build the delivery PDF and HTML for the selected job.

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

## As-built reconstruction in 1.4.0

The agent uses drawing features to interpret the measured cloud, fits independent CAD surfaces and derives additional dimensions from them. Original measurements stay in place. Missing faces, unstable fits and unresolved locations remain blank. No input CAD is required. Follow the [private plan and review procedure](einscan-rigil/skills/rigil-inspection/references/reconstruction.md) in the project environment with NumPy, SciPy and Open CASCADE (OCP). The runner exports a private STEP of supported surfaces and a per-location evidence record. Reconstructed surfaces never become independent design references.

## Industrial reports

Use the [report workflow](einscan-rigil/skills/rigil-inspection/SKILL.md#build-the-dimensional-check-report) and [template rules](einscan-rigil/skills/rigil-inspection/templates/industrial/rules.md) for both formats. The agent prepares the private job manifest from reviewed scan and drawing evidence. It includes source dimension order, values, drawing placements and projection landmarks. The report command produces the linked PDF and offline HTML together. It preserves the engine's own validation outputs.

Run from the marketplace root with Python 3.11 and PyMuPDF 1.27.2.3. The example generator requires a new destination. Keep its generated files outside this repository.

```sh
python -B einscan-rigil/skills/rigil-inspection/scripts/industrial_example.py ../coupon-example
python -B einscan-rigil/skills/rigil-inspection/scripts/rigil.py report --job ../coupon-example/job.json --output ../coupon-repeat
python -B -m unittest discover -s tests -v
```

The single fictional example has one plate with five dimensions, two bore locations, one callout and one inaccessible thickness. Compare both export hashes. Use the same host, fonts, assets, software versions and inputs for byte-level tests. The Windows master uses Segoe UI, Calibri and Consolas. Built-in fallback fonts may change line lengths and output bytes on another system. Existing batch exporters remain available for compatibility.

## Verify the package

Run `python -B -m unittest discover -s tests` from this directory. Tests use synthetic data and require no scanner, API key or project files. For a live check, use a copy of the inspection project with a separate output directory and run the offline workflow above.
