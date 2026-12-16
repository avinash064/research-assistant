# Private RIS operations

Run commands in the research assistant repository with the existing virtual environment on PATH.

```sh
export PATH="$PWD/../.venv-grounding/bin:$PATH"
deploy/ris-service.sh status
deploy/ris-service.sh health
python -m ris.artifacts.papers --snapshot --verify
python -m ris.artifacts.papers --search DETR
```

## Data ownership and availability

PostgreSQL on the Mac remains authoritative for accounts, permissions, paper search, full text, vectors and analyses. The Mac also retains the artifact index, existing files, workflow state, editions, credentials and ledger. No second database is required.

| Location | Contents |
| --- | --- |
| /Volumes/Expansion/RIS Studio/papers/objects | Newly retained public paper source files and extracted assets stored by SHA-256 |
| /Volumes/Expansion/RIS Studio/papers/catalog.jsonl | Searchable public metadata, permitted abstracts, available analysis types and revision identifiers |
| /Volumes/Expansion/RIS Studio/backups | Encrypted archives with companion HMAC files |
| var/logs/heartbeat.json | Minute heartbeat with volume availability, free space and public record count |

Analysis respects retention and display rights. A search result alone does not trigger a PDF download. The server refreshes the snapshot every minute when it can verify the volume. Existing identical local objects stay in place. External writes reserve 5 GiB and verify the digest. If Expansion is unavailable, reconnect the original volume and retry failed analyses. The Mac retains local search and existing editions. Avoid unplugging a drive while a model or analysis is using it. The public snapshot and paper files are readable to anyone with physical access to the drive.

## Recovery

```sh
python deploy/recovery.py backup
archive="$HOME/Library/Application Support/RIS/Backups/ris-20261215-175910.ris"
python deploy/recovery.py verify "$archive"
python deploy/recovery.py drill "$archive"
python deploy/recovery.py restore "$archive" --target "$HOME/RIS-recovery-$(date +%s)"
```

Use a quiet window with no running jobs. Check free space before each backup and drill. Backups are manual. Database dumps and SQLite copies are individually consistent. Concurrent writes across the different stores are outside that guarantee. Back up the private recovery.key under ~/Library/Application Support/RIS separately in a secure offline location. Losing it prevents recovery from either archive. Preserve the .hmac file with each archive.

The drill uses a fresh PostgreSQL instance on a private socket and checks restored SQLite stores and editions. Restore extracts to a new directory and leaves production untouched. Restore research.dump with pg_restore into an empty PostgreSQL database with the required extensions available. Verify grants and job state before switching services. Restore expansion/papers to the verified drive as a separate step. The initial December 15 snapshot predates the external paper tier. Subsequent archives include that tier. Model manifests are backed up. External model weights are replaceable and excluded.

## Service and privacy checks

LaunchAgents run independently of the desktop window while the Mac account is logged in. The server retains one prior 8 MiB log segment per service. Check heartbeat age, service health and the last server log after a restart. A loopback success does not establish connectivity from a tailnet client.

Run `python deploy/local_gateway_check.py` during an idle interval. It issues a temporary five-request key, measures repeated prompts, closes a stream early, verifies the queue accepts another request and revokes the key. Remote checks are documented in [the deployment guide](README.md).

Plan C extracts evidence. Plan L uses local inference. Plan A uses eligible public source material through the configured free Gemini account with local fallback. An authorized remote account must also be individually listed in var/online/remote-gemini.json. It gains no Studio or model administration rights. Private research questions retrieve authorized passages locally. Generated interpretations are separate from their sources. Conversations are kept in the current page only.

## Qualification on December 15, 2026

The [existing automated evaluation](../docs/qualification/plan-l-qwen3.5-4b.md) measured 36 valid JSON results across vision, language and non-AI papers, 51.8 median decoding tokens per second and 4.64 GiB peak memory. The old engine-down probe could start the engine again. The replacement test simulates unavailable inference. Scientific accuracy still requires human review. No larger model has been qualified. Persistent disk KV caching is disabled. A repeated 24-token prompt reused 23 tokens in memory.

The restored archive contained 243 papers, 1,366 artifacts, seven users, 15 book access records and 11 edition manifests. Both encrypted copies measured 11,001,466,912 bytes. The server and model restarted successfully. The gateway recorded an interrupted stream and accepted a follow-up request. See P7.41 evidence for the service tests. On 16 December both [tailnet HTTPS routes](../docs/qualification/tailnet-server-acceptance.md) responded from the host. Independent client verification remains pending. GraphRAG waits for review of the canonical scientific evidence prerequisites.

The signed bundle passed 273 tests with nine opt-in cases skipped. Six additional Studio and detector corpus tests passed against the host files. The three remaining browser cases passed separately with a temporary database and a disposable account. Run `RIS_TEST_EDITION=J-f05238c279324e47 python deploy/browser_check.py` from the project root on this host. The test compares current weekly and daily listings against the authenticated feed instead of assuming fixed historical counts.
