"""P0.07 / P0.08: verify hosted reasoning-provider access with a zero-cost authenticated call.

Run: python -m ris.qualify.provider_probe google|nvidia|huggingface
Exit 0: the credential was verified by an authenticated call.
Exit 3: credentials absent (nothing was sent). Exit 1: credentials present but rejected/failed.
Exit 4: INCONCLUSIVE: the zero-cost call does not validate the key (NVIDIA's model list is public and
        returns 200 even for a bogus key, verified 2026-12-13). Pass --allow-min-spend to send one
        max_tokens=1 chat completion, which uses API credits and needs approval.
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
    "huggingface": {
        "env": ["HF_TOKEN", "HUGGING_FACE_HUB_TOKEN"],
        "url": "https://huggingface.co/api/whoami-v2",
        "auth": lambda key: {"Authorization": f"Bearer {key}"},
        "list_key": None,
        "note": "Zero-cost identity check. Only validity and token role are recorded (no username).",
    },
    "nvidia": {
        "env": ["NVIDIA_API_KEY", "NGC_API_KEY"],
        # /v1/models is PUBLIC: it returns 200 with no key and with a bogus key. It cannot validate a key.
        "url": "https://integrate.api.nvidia.com/v1/models",
        "validates_key": False,
        "auth": lambda key: {"Authorization": f"Bearer {key}"},
        "list_key": "data",
        "note": "Model listing is public; a generation smoke test (P5.03) is needed to prove inference entitlement.",
    },
}


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    name = argv[0] if argv else ""
    if name not in PROVIDERS:
        print("usage: python -m ris.qualify.provider_probe google|nvidia|huggingface", file=sys.stderr)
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
    if spec["list_key"] is None:
        body = r.json()
        token = ((body.get("auth") or {}).get("accessToken") or {})
        print(f"result: OK (token valid via {key_var}; account type={body.get('type')}; "
              f"token role={token.get('role', 'unknown')})")
        print(f"note: {spec['note']}")
        return
    models = r.json().get(spec["list_key"], [])
    ids = [m.get("name") or m.get("id") for m in models]
    if spec.get("validates_key", True):
        print(f"result: OK ({len(ids)} models visible via {key_var})")
        for mid in ids[:40]:
            print(f"  {mid}")
        print(f"note: {spec['note']}")
        return
    print(f"listing reachable ({len(ids)} models) but this endpoint does not validate keys")
    if "--allow-min-spend" not in argv:
        print("result: INCONCLUSIVE (re-run with --allow-min-spend for a 1-token authenticated call)")
        raise SystemExit(4)
    model = next((m for m in ids if "nemotron" in m and "lightning" in m), None) or next(
        (m for m in ids if "nemotron" in m), ids[0] if ids else None)
    r = httpx.post("https://integrate.api.nvidia.com/v1/chat/completions", timeout=60,
                   headers={**spec["auth"](os.environ[key_var]), "User-Agent": USER_AGENT},
                   json={"model": model, "max_tokens": 1, "messages": [{"role": "user", "content": "ok"}]})
    if r.status_code == 200:
        print(f"result: OK (1-token completion accepted by {model} via {key_var})")
        return
    print(f"result: FAILED HTTP {r.status_code} on 1-token completion: {redact(r.text[:300])}")
    raise SystemExit(1)


if __name__ == "__main__":
    main()
