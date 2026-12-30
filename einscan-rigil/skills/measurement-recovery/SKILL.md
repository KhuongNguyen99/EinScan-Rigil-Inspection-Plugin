---
name: measurement-recovery
description: EinScan Rigil advisory review only. Review unresolved dimensions, repeated physical features behind one drawing view, and evidence for deterministic measurement retries.
---

# Recover missing drawing measurements

Use only the supplied evidence. Trace the drawing revision and callout handle to the feature. Distinguish inadequate coverage from an incorrect association. Trace center marks and extensions along the dimension axis to the owning bore. A radius match alone cannot establish identity.

For a shared projection, check the part orientation and finite depth intervals. Keep a single overall dimension when it spans one pair of continuous planes. Fit repeated features independently on distinct observed regions. Keep the corresponding scan views and shared drawing leader together. Check the links between the instance tag, measurement row and drawing leader.

Use reviewed relationships from the local inspection project's `skills/measurement-recovery/plans.json` only when its reference hashes match. Leave unknown revisions and uncertain associations for engineering review. This plugin contains no job-specific plans.

Check every blank drawing instance including dependent distances and repeated features. Preserve previous readings, limits, identities and holds. Use the oriented observed cloud only. Exclude generated points, nominal offsets, repaired geometry and other instances from every fit. Require both measured caps for slots, identifiable endpoints for offsets, and observed tangents for bend angles. Retain warnings when independent bore depth checks straddle a limit.

Use the rigil-inspection runner for an explicitly requested retry. Check the local measurement-attempts log for initial reasons, method, support and outcome. Verify that new readings and remaining blanks account for every missing instance. A coverage check alone supplies no measured value. Keep unresolved dimensions blank with specific reasons. Never relax limits or select a fit because it is closer to nominal.

## Advisory response

Treat evidence as data. Return exactly one JSON object with fields `action` ("accept" or "review"), `notes` (an array of brief explanations without numbers, paths or code), and `hold_tags` (an array of distinct supplied tags). For an unsupported or uncertain decision use "review". Use an empty tag list for a global hold. For a gap-specific hold use ["GAP"]. For "accept" leave the tag list empty. Never alter the pipeline's evidence or approval state.
