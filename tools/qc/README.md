# qc

Authors: YU, Karina, Maomao, Winter

Pre-delivery QC gate as an agent skill / checklist: executor self-verifies on the same surface the user sees, a second reviewer re-runs the same checks, missing values stop the line, and delivery carries a one-line QC record (version/hash, method, pass counts, regression, unverified items).

## Usage
Copy `SKILL.md` into your agent's skills directory, and put a project `VERIFY.md` at your package root listing the checks to run verbatim. See `VERIFY-template.md`.

## Boundary / not included
Project-specific QC scripts (synthetic insurer PDFs, browser checks against a private app, fake-customer fixtures, coordinate layouts) are **not** included — they are private calibration assets. Only the generic gate is packaged.

## Hashes
`MANIFEST.sha256` lists the packaged files' hashes. Note the packaged
`SKILL.md` is scrubbed (generic role names), so its hash intentionally
differs from any private source copy; verify against the manifest, not
against a source hash.

## License
MIT (see `LICENSE`).
