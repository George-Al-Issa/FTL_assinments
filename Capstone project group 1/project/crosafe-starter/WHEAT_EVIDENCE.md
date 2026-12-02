# Wheat guide evidence

## Interface

[`crosafe/wheat_evidence.json`](crosafe/wheat_evidence.json) is the evidence catalog for the farmer guide and any assistant that needs the same recommendations. Each rule has a stable ID, an English and Arabic finding and action, a source ID, and optional conditions. Source records carry the citation, link, and study conditions.

The existing farmer recommendations endpoint returns matching `evidence` when called with `crop=wheat`. It filters by the farmer's selected soil texture and the saved field's irrigation type. The guide shows the findings, actions, references and study scope. The existing weather endpoint separately displays short-term alerts.

## Evidence limits

- Northern Syria field trials support the direction of the guidance. Check soil measurements, cultivar, water supply and local extension advice before translating a finding into a sowing date, fertilizer rate or irrigation volume.
- Use the source and applicability fields together when generating an answer. Missing field measurements should lead to a measurement or consultation step. GAEZ soil codes do not determine soil texture without a verified legend.
- Treat study findings, short-term forecast events and demo harvest estimates as different inputs. The catalog does not establish a field-specific yield gain, emissions estimate, or pollution reduction.

## Full-text files

Run `python scripts/download_wheat_references.py <folder>` from the CroSafe project folder. It retrieves the source PDFs with recorded full-text links and reports citation-only studies separately. The guide reads the curated catalog locally and does not depend on these downloads at runtime.

## Maintaining decisions

For each new rule, record the study location, crop, trial conditions and what the result supports. Add the source to the catalog, write a conditional action only as far as the evidence supports it, and verify it appears for the intended field settings. Keep the original text at the source and summarize the finding in the catalog.
