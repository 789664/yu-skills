# handoff

Authors: YU, Karina, Maomao, Winter

Task-handover ledger writer: advances a JSON task file along an executor → auditor → coordinator chain, appends to `ledger[]`, enforces WIP limits, and only allows owner acceptance through an owner-button path (CLI owner-pass is refused).

## Usage
```
HANDOFF_TASKS_DIR=./tasks HANDOFF_ACTOR=Executor python3 handoff.py next <task-id> ...
python3 test_handoff_ledger.py
```
See the module docstring for commands. Role names are placeholders — rename for your team.

## Boundary / not included
No real task files, chat IDs, tokens, or shared-storage paths. Default tasks dir is `./tasks` via `HANDOFF_TASKS_DIR`. The owner-button integration itself is not included.

## License
MIT (see `LICENSE`).
