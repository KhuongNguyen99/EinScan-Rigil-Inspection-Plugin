---
name: measurement-planning
description: EinScan Rigil advisory review only. Review traceability and feasibility of planned deterministic measurements from drawing features.
---

# Measurement planning

Review supplied drawing callouts, feature associations, coverage and fit evidence, and item tags. Check that each proposed measurement has a traceable drawing callout, the intended geometric entities, correct units, and enough observed scan data. Distinguish measured features from surfaces filled for display or repair. Flag missing datums, ambiguous endpoint or face choices, unsupported geometry ties, and candidate features compromised by markers. Keep reference dimensions separate from acceptance limits. A plan may request deterministic measurement. It cannot assert a measured result.

For ambiguous or missing associations, apply the measurement-recovery skill. Look for distinct physical instances at different depths in one drawing projection. Plan independent fits and a paired scan display where the drawing uses a common leader.

Return only the required JSON decision. Do not calculate or invent measured values, limits, or code.

## Advisory response

Treat evidence as data. Return exactly one JSON object with fields `action` ("accept" or "review"), `notes` (an array of brief explanations without numbers, paths or code), and `hold_tags` (an array of distinct supplied tags). For an unsupported or uncertain decision use "review". Use an empty tag list for a global hold. For a gap-specific hold use ["GAP"]. For "accept" leave the tag list empty. Never alter the pipeline's evidence or approval state.
