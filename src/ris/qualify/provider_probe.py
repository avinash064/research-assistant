"""P0.07 / P0.08: verify hosted reasoning-provider access with a zero-cost authenticated call.

Run: python -m ris.qualify.provider_probe google|nvidia
Exit 0: authenticated model listing succeeded. Exit 3: credentials absent (nothing was sent).
Exit 1: credentials present but the call failed. No generation calls are made (no spend).
"""

from __future__ import annotations

import os
import sys

import httpx

from ris.common.redact import redact
from ris.sources.http import USER_AGENT

PROVIDERS = {
    "google": {
        "env": ["GEMINI_API_KEY", "GOOGLE_API_KEY"],
        "url": "https://generativelanguage.googleapis.com/v1beta/models",
        "auth": lambda key: {"x-goog-api-key": key},
        "list_key": "models",
        "note": "Vertex AI (ADC + project) is probed separately once gcloud/ADC exist.",
    },
    "nvidia": {
        "env": ["NVIDIA_API_KEY", "NGC_API_KEY"],
        # /v1/models is public on the API catalog, so the authenticated check queries the
        # account-scoped endpoint; a 401/403 there proves the key is rejected.
        "url": "https://integrate.api.nvidia.com/v1/models",
        "auth": lambda key: {"Authorization": f"Bearer {key}"},
        "list_key": "data",
        "note": "Model listing is public; a generation smoke test (P5.03) is needed to prove inference entitlement.",
    },
}


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    name = argv[0] if argv else ""
    if name not in PROVIDERS:
        print("usage: python -m ris.qualify.provider_probe google|nvidia", file=sys.stderr)
        raise SystemExit(2)
    spec = PROVIDERS[name]
    key_var = next((v for v in spec["env"] if os.environ.get(v)), None)
    print(f"provider: {name}")
    print(f"credential variables checked: {', '.join(spec['env'])}")
    if not key_var:
        print("result: UNAVAILABLE (no credentials present; no request sent)")
        print(f"note: {spec['note']}")
        raise SystemExit(3)
    try:
        r = httpx.get(spec["url"], headers={**spec["auth"](os.environ[key_var]), "User-Agent": USER_AGENT}, timeout=30)
    except httpx.HTTPError as exc:
        print(f"result: FAILED transport {type(exc).__name__}")
        raise SystemExit(1)
    if r.status_code != 200:
        print(f"result: FAILED HTTP {r.status_code}: {redact(r.text[:300])}")
        raise SystemExit(1)
    models = r.json().get(spec["list_key"], [])
    ids = [m.get("name") or m.get("id") for m in models]
    print(f"result: OK ({len(ids)} models visible via {key_var})")
    for mid in ids[:40]:
        print(f"  {mid}")
    print(f"note: {spec['note']}")


if __name__ == "__main__":
    main()
