# Reconstruct the measured part

Use a private working directory for each scan. The agent prepares the feature map and CAD. The operator only needs to supply the applicable drawings and scan, plus any independent measurements they choose to provide. Keep all part identities, prompts containing job data, point selections, registration transforms and model files outside the plugin.

## Separate design intent from the actual part

1. Identify each component, drawing revision, projection, section, datum, tolerance and repeated location. Use the drawing to decide which entities to model, how they connect and exactly where to evaluate each dimension. A design STEP can help with orientation and region searches. Treat its dimensions as nominal.
2. Register visible geometry to the drawing frame with a rigid transform, known units and independent datum checks. Keep the inverse transform and side labels. Never scale the cloud to achieve a nominal fit. Remove table, fixtures, target disks, mixed returns, welds outside the intended surface and repaired points. Preserve the original vertex indices. Examine at least two projections for symmetry, reversed axes, incorrect component matches or confusion between a rim and a wall.
3. Keep valid direct readings. Inventory every remaining location once. Before fitting, choose its region, minimum usable span, allowable residual, refit spread and quality checks based on sampling, surface condition, datum quality and required resolution. Keep the actual measurements free to differ from the drawing. Fit nominally equal, parallel, concentric or symmetric features separately. Do not constrain away the defect being inspected.
4. Construct a parametric as-built model in millimeters from the fitted entities. Start with primary datums, then supporting surfaces, axes, profiles and physical edges. Build separate components in their observed installed positions. Use the measured relationships to complete sketches, features and solids wherever geometry is resolved. Retain surface patches or open shells where a solid would require guessed material. An idealized closure, if useful for illustration, belongs in a separate display model and cannot become a measurement input.
5. Compare the model to measured points withheld from each fit, check residuals by region and direction, vary reasonable masks, and inspect the overlay in relevant sections. Resolve systematic offsets, stack-up inconsistencies and alternate fits. For each candidate ask whether changing an unseen parameter could change the result while leaving the measured cloud just as consistent. If yes, leave the value null. A good global fit cannot compensate for an unobserved local feature.
6. Derive additional checks from supported entities. Use the actual drawing endpoints, direction and station. Preserve holds, prior readings, and location labels. Never pick a fit by its similarity to nominal. Confirm a tight or limit-sensitive result independently and flag it for gauge review when needed. Keep an unstable result blank even when it looks plausible.

## What can be recovered

| Evidence | Decision |
| --- | --- |
| Sufficient measured arcs at several depths on each of two walls | Fit both axes. A center distance can be recovered without observing either center directly. Verify both walls span the required section. |
| Separated patches of two actual faces | Fit planes independently. Evaluate angular difference, parallel spacing or a justified theoretical intersection inside the supported region. A parallelism tolerance in length units is not an angle. |
| Two wall fits and a visible datum at the required station | Intersect the measured axes with the measured datum. Distinguish a face gap, a distance along an axis and a center spacing. |
| A small occlusion interrupts a continuous feature | Use surrounding measured returns only if they identify the same surface on both sides and the result survives masking. Never infer the absence of a hole. |
| A face is entirely hidden, only one slot end is visible, a thread lacks opposing crests, or an original edge is consumed by a joint | Leave dependent checks blank. A visible front face and specified stock thickness do not measure a back face. |
| One of several copies lacks support | Keep that location null. Never borrow its mate's fit. |
| A calibrated independent reading is explicitly supplied | Use only for the stated feature and location in a job allowing manual evidence. Record the source and any dependency. Never import it into a scan-only job. |

## Measured STEP and private evidence

Run the main runner with `reconstruct --source REVIEW_FOLDER --job PLAN.json --output NEW_MODEL_FOLDER --project PROJECT`. Use the original drawing-review folder from the selected inspection. This local helper uses NumPy, SciPy and Open CASCADE (OCP) in the inspection environment. An existing complete engine inspection can use its corresponding observed review package. If one is missing, prepare a separate guided review from the same verified raw inputs without replacing saved inspections. Never place generated CAD in the reference inputs, use it to authorize gap repair, or rerun it as independent design CAD.

Create the private JSON plan yourself. Coordinates, feature names, counts and units belong to that job. Use one plan per observed scan.

- `scan` and `scan_sha256` identify the selected measured PLY in `review.json`. Preserve the native input digest privately.
- `drawings` maps each component part identifier to `file`, `sha256`, string `revision` and `revision_handle` for the DXF title-block text, or `revision_page` for PDF. For a raster sheet also record the verified `visual_revision` and `revision_region` from visual review. Confirm every association by reading the actual sheet.
- `features` maps private feature IDs to `kind` (plane or cylinder), `indices` (zero-based original PLY vertex indices, or a relative one-dimensional integer .npy file with `indices_sha256`), `evidence` (observed side, station, selection and exclusions), `min_span_mm`, `max_rms_mm` and, for a cylinder, `axis_seed` (three scanner-frame direction components). Use free fits and independent masks. Do not supply target sizes, fixed directions or synthetic points. Record unsupported features with empty indices or a blank check.
- `checks` is an ordered list for the locations considered for recovery. Each needs `part`, full location `tag`, `unit` (in, mm or deg), `handle` for a DXF dimension or `page` and `region` for PDF, `kind`, ordered feature IDs in `features` and `max_spread` in the report unit. For an impossible check use `kind` of `unmeasured`, empty `features` and a specific `reason`. Skip already populated measurements.

| Kind | Required entities | Meaning |
| --- | --- | --- |
| `diameter` | Cylinder | Diameter of the observed cylindrical wall |
| `plane_angle` | Two planes | Smaller unsigned angle in degrees, zero for parallel faces |
| `plane_spacing` | Two parallel planes | Perpendicular separation along the mean normal |
| `axis_spacing` | Two parallel cylinders | Perpendicular distance between axes at the midpoint of common observed depth |
| `axis_offset` | Cylinder, parallel plane | Perpendicular axis-to-plane offset at the midpoint of common observed depth |

The helper rejects underconstrained patches, high residuals, poor depth or angular coverage, mixed supports in a pair, and excessive refit spread. Its numerical checks are screening rules. They do not establish drawing intent, adequate uncertainty or acceptance. In particular, the midpoint methods are inappropriate for a prescribed end station or a varying gap. Do not reinterpret them as local checks. Review both independent fits and the full fit in `evidence.json`. The optional `as-built.step` contains fitted CAD faces in the scan frame. Face trimming boundaries are visualization extents, never measured edges. With no supported faces the receipt records blanks and there is no STEP.

For geometry beyond these operations, use a private, deterministic CAD construction script with the same evidence checks. Examples include fitting an observed profile, sectioning a tapered surface or computing the theoretical sharp formed by observed faces. Save a reproducible script, feature IDs, source masks, transforms, STEP, fit diagnostics, coverage at the actual station, alternative-fit results, exact value or null reason and any uncertainty warning. Use only physical features backed by the selected observations. If no defensible construction exists, preserve the blank.

## Report handoff

Place the model folder below the private report job directory. Add `reconstruction` to the private job with relative `file` pointing to the receipt, its `sha256`, the selected PLY's `scan_sha256` and a `reviewed` list of only the recovered location tags that passed the evidence review. For every check in this receipt, leave the corresponding slot in `values` null in the manifest. The renderer binds only the reviewed recoveries, checks the evidence and model digests, component, drawing revision, tag and units, and rejects collisions. Omitted and unsupported candidates stay blank. Record direct readings and separately verified custom operations through the ordinary measurement manifest, retaining their methods privately. Never use both routes for the same location.

Show each filled location on an actual scan projection, using a leader or construction line for a derived center or axis. Show unsupported tags only in the drawing and register. Preserve the industrial layout. Keep model provenance private and communicate coverage, uncertainty and additional recovery counts separately. Compare the model, values, nulls and reports across repeat runs. A reproducible result still needs engineering review.
