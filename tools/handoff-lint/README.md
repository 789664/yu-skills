# handoff-lint

Authors: YU, Karina, Maomao, Winter

Lints a delivery note for four required fields (method / unverified items / proving test / version with a hex id). Warn mode exits 0, enforce mode exits 2.

## Usage
```
python3 handoff_lint.py --mode warn < note.txt
python3 test_handoff_lint.py
```

## Boundary / not included
No team data. Field names and done-words are Traditional Chinese defaults — localise before publishing if needed.

## License
MIT (see `LICENSE`).
