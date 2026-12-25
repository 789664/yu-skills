# extraction-engine (generic core)

Authors: YU, Karina, Maomao, Winter

Generic label-anchored extraction helpers over positioned PDF text items (`{str,x,y,x2,y2,page}`): label lookup, row clustering, text/pattern fields, premium/period/birth extraction, plus ID/date/money validators. Silent wrong values are the enemy: helpers return low-confidence fields instead of guessing.

## Usage
```
node --test test-generic.mjs
```
Field factories are built in; no private dictionary module is required.

## Boundary / not included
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

## License
MIT (see `LICENSE`).
