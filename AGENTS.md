# Research Intelligence Studio: agent entry point

Before anything else, read `.agent/AGENTS.md` (operating policy), `.agent/ARCHITECTURE_INVARIANTS.md` and
`.agent/HANDOFF.md`, then run:

```bash
../.venv-grounding/bin/ris-mem session start --agent <name> --plan "<plan>"
```

The Task Ledger (`.agent/ledger/tasks.sqlite`) is the authoritative engineering record.
This repository is independent of the parent Grounding DINO/SAM repository. Keep RIS work inside this directory.
