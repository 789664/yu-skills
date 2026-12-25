# Private boundary

**Private — never publish (coordinate table & calibration assets):**
- `coords.js` — overlay coordinate table (the private boundary named in the dispatch)
- `packs.js` — per-insurer template fingerprints / pack configuration
- `extract.js` — insurer-specific extraction adapter (role anchors, pack rules)
- `dict.js` — field-label dictionary and product defaults
- `occupation.js`, `yegao.js`, `blockers.js`, `vehicle.js` — product/insurer rules
- All fixtures, template PDFs, fonts, reply templates, CRM code

**Public candidate in this package:** generic label-anchored helpers
(`fields.js`) and validators (`validate.js`) only. Field factories
(`field/lowField/highField`) are defined in `fields.js`; the private
`dict.js` is not imported and not required. Insurer names in comments were scrubbed.
