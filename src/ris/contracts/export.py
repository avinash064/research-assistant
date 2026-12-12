"""Export canonical contracts as JSON Schema files under contracts/.

Run: python -m ris.contracts.export [--check]
``--check`` exits 1 if any committed schema is stale (used in tests/CI).
"""

from __future__ import annotations

import sys

from ris.common.io import atomic_write_text, pretty_json
from ris.common.paths import repo_root
from ris.contracts.models import EXPORTED, SCHEMA_VERSION


def render() -> dict[str, str]:
    out = {}
    for name, model in EXPORTED.items():
        schema = model.model_json_schema()
        schema["$id"] = f"https://ris.local/contracts/{name}/{SCHEMA_VERSION}"
        schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
        out[f"{name}.schema.json"] = pretty_json(schema)
    return out


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    target = repo_root() / "contracts"
    stale = []
    for fname, text in render().items():
        path = target / fname
        if "--check" in argv:
            if not path.exists() or path.read_text() != text:
                stale.append(fname)
        else:
            atomic_write_text(path, text)
            print(f"wrote contracts/{fname}")
    if "--check" in argv:
        print("stale: " + ", ".join(stale) if stale else "all contract schemas up to date")
        raise SystemExit(1 if stale else 0)


if __name__ == "__main__":
    main()
