# Decisions Needed

1. **AOI boundary source for Punjab**
   - Options: approved district/state polygon; surveyed project polygon; no project AOI.
   - Recommendation: use an authoritative government or published administrative boundary with a recorded source/version.
   - Blocked until answered: exact Punjab imagery, label intersection, spatial blocks, and leave-one-region-out evaluation.

2. **AOI boundary source for Western Uttar Pradesh**
   - Options: define a district set approved by the research supervisor; use a published agro-climatic boundary; use state-wide Uttar Pradesh (not Western-UP-only).
   - Recommendation: a documented district set or a supervisor-approved polygon, with Western Uttar Pradesh identity not inferred from Delhi/NCR or a center point.
   - Blocked until answered: Western-UP imagery, labels, AOI, and regional test fold.

3. **AOI boundary source for Maharashtra**
   - Options: approved districts; state boundary; surveyed project area.
   - Recommendation: use districts or a published polygon with explicit provenance.
   - Blocked until answered: exact study coverage and imagery alignment.

4. **AOI boundary source for Karnataka**
   - Options: approved districts; state boundary; surveyed project area.
   - Recommendation: use districts or a published polygon with explicit provenance.
   - Blocked until answered: exact study coverage and imagery alignment.

5. **AOI boundary source for Bihar**
   - Options: approved districts; state boundary; surveyed project area.
   - Recommendation: use districts or a published polygon with explicit provenance.
   - Blocked until answered: exact study coverage and imagery alignment.

6. **Cotton handling**
   - Options: obtain Cotton-compatible labels and imagery; revise the target schema to exclude Cotton; map a broader source class to Cotton only with independently approved semantics.
   - Recommendation: obtain licensed, independent Cotton ground truth before adding Cotton.
   - Blocked until answered: six-class target and any model head.

7. **Target class schema**
   - Options: retain Wheat/Rice/Cotton/Sugarcane/Maize/other; select a compatible 13-class mapping; use a smaller or region-specific schema.
   - Recommendation: retain the six approved classes until compatible data is identified.
   - Blocked until answered: label mapping, metrics, and model output mapping.

8. **Label source**
   - Options: government ground-truth data with permission/license; a public crop-field dataset with verified coverage; a project-collected survey; revise the benchmark scope.
   - Recommendation: choose an independently collected, licensed, spatially assigned dataset rather than reusing model-derived land-cover maps.
   - Blocked until answered: real target-class ground truth and five-region evaluation.
