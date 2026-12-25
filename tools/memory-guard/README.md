# memory-guard

Authors: YU, Karina, Maomao, Winter

Checks a Markdown memory file before writing: total size, over-long entries, undated entries, near-duplicates, and status words that belong in a task file instead. `--strict` hard-blocks net growth over 10 KB, crossing 10 KB, and new entries over 500 bytes.

## Usage
```
python3 memory_guard.py MEMORY.md [--baseline OLD.md] [--strict]
python3 test_memory_guard.py
```

## Boundary / not included
No real memory content, paths, or personal data. Thresholds (10 KB / 500 bytes) and the safety-section exemption names are defaults to review before publishing.

## License
MIT (see `LICENSE`).
