# pii-deidentify

Authors: YU, Karina, Maomao, Winter

De-identifies calibration samples (JSON text items with coordinates) by same-format fake-value replacement: names, Taiwan IDs (checksum-valid fakes), plates, phones, addresses, birthdays, policy/card/bank numbers. Same original → same fake within a run; the mapping table is never written out. Labels, amounts, dates and coordinates are untouched.

## Usage
```
python3 deidentify_samples.py in.json out.json
node test-deidentify.mjs
```
Known limit: a bare name with no label cannot be recognised by rule — manual item-by-item check required before sharing any de-identified sample.

## Boundary / not included
No real samples. Test fixtures are synthetic. Private samples must stay in a private area and never enter shared storage.

## License
MIT (see `LICENSE`).

Note: the original full deidentify test suite imports private app modules (yegao/packs/validate) and is excluded; this package ships a standalone synthetic test only. Audit must decide whether to port the full suite.
