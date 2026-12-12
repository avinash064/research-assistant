<!-- GENERATED from .agent/ledger/tasks.sqlite by `ris-mem project`. Do not edit by hand. -->

# Failures and failed approaches

Do not repeat an approach listed here without addressing its recorded root cause.

## F-c6f7c7a1 [resolved] ris-mem evidence run swallowed --kind into the command (argparse REMAINDER)

- Task: P0.01; categories: workflow_consistency
- Reproduce: ris-mem evidence run P0.01 --kind test -- python -m pytest
- Expected: --kind parsed as option; command after --
- Actual: argparse: --kind required (captured by REMAINDER positional)
- Root-cause hypothesis: REMAINDER positional after task consumes all following tokens
- Fallback: split argv on literal -- before argparse
- Regression test: tests/test_memory_cli.py::test_evidence_run_splits_command_after_double_dash

## F-cea101c6 [blocked] Gemini Notebook MCP probe cannot run: gcloud not installed

- Task: P0.14; categories: dependency, provider
- Reproduce: python -m ris.qualify.notebook_probe
- Expected: tools/list returns tool catalogue
- Actual: gcloud_missing (exit 3)
- Root-cause hypothesis: prerequisite not installed; user chose to install gcloud themselves
- Fallback: Plan C continues without Notebook; adapter + config ready
- Regression test: tests/test_gemini_notebook.py

