# Replace a Hetzner recovery snapshot

Read [ownership](../ownership-matrix.md) and [security](../../SECURITY.md) first.
This procedure creates a recovery backup without stopping applications or
changing their configuration. It is a file/data backup, not a bootable disk image.

## Recovery coverage

| Recovery target | How it is backed up | Latest recorded verification |
|---|---|---|
| Primary VPS, daily | Restic timer for the configured legacy paths | On 9 December 2026 the repository passed a structural check after pruning. All 11 retained snapshot IDs were present. |
| Primary VPS, manual | Encrypted configuration archive and a separate consistent Console SQLite snapshot | Both cloud archives were downloaded and their SHA-256 hashes matched on 8 December. |
| Router and Mac recovery material | GhostRoute owns the encrypted router configuration, storage and control-machine recovery bundle | Authenticated local decryption and configuration hashes checked. The cloud snapshot was listed. |
| Hermes, manual | Encrypted host settings, PostgreSQL and Redis dumps. One application SQLite snapshot was also retained in the December refresh. | Local decryption checked. Cloud upload receipts and object metadata recorded. The scheduled job is disabled in inventory. |

For a restore, select the receipt for the affected component. The scheduled
job's path list and each manual archive's manifest define their respective
coverage. Application owners manage additional data recovery requirements.

## Daily backups and independent recovery sets

The canonical primary VPS repository remains the target of the daily timer.
For a manual refresh, keep the new recovery set separate from the daily
repository and record the precise archive and snapshot in a private receipt.
Check the source scope, authenticated local archive and isolated cloud
restore before retiring a working recovery set. Record incomplete database
coverage and any failed verification against that specific archive.

For SSH, VPN or post-quantum migration work, back up only the configuration,
encrypted secrets, trust material and service definitions needed to restore
that access. Do not copy unrelated application databases, market-data or
analytics history, caches, or logs by default. Back up application data
separately only when its recovery is explicitly in scope. Review the input
list before creating temporary database snapshots.

An upload receipt and an object listing establish that encrypted objects are
present. A download cap can still block a restore. In that case retain the
last verified recovery set until a later download and restore check passes.
Review the individual daily retention policies before forgetting snapshots.
[Backblaze data caps](https://www.backblaze.com/docs/cloud-storage-data-caps-and-alerts)

### Reclaim space after retiring a snapshot

`restic forget` removes the selected restore point. Run `prune` separately
to reclaim space from data no remaining snapshot references. Use the same
repository for every command below. Do not prune an independent recovery
repository as part of this procedure.

```sh
restic snapshots --json
restic prune --max-unused 0 --dry-run
restic check
restic prune --max-unused 0
restic snapshots --json
restic check
```

Save both snapshot lists privately and confirm every pre-prune ID is still
present. Review the dry-run's repack size against the download cap before
applying it. Restic reads and rewrites partly used packs to recover the
unused space. If bandwidth is constrained, use `--max-repack-size 0` for
both the preview and the actual prune to leave partly used packs in place.
Use Restic's repository lock and do not delete objects directly in cloud
storage. The default `check` verifies repository structure and references,
not the contents of every data pack or a full restore.
[Restic prune documentation](https://restic.readthedocs.io/en/stable/060_forget.html)

To confirm cloud space was reclaimed, compare the live object listing with
the provider's version listing for the same repository prefix. Older object
versions may count toward storage even when they are not in the live listing.
[Backblaze file versions](https://www.backblaze.com/docs/cloud-storage-file-versions)

## November recovery repository consolidation

On 2026-11-15 the operator explicitly requested deletion of **both** previous
repositories, including Hermes, leaving only the fresh Hetzner backup. This
supersedes the initial plan to retain 21 historical Hetzner snapshots.

At the end of the consolidation the bucket held `vps-hetzner-prod/`: an independent encrypted
repository uploaded from the verified Mac copy (15 objects, 174,605,253 bytes).
At that time the sole snapshot was `db645122`, with original source ID `185637d6`.
All encrypted object sizes and SHA-1 checksums matched B2 upload responses and
a subsequent version listing. Cloud download verification remains subject to
the account's `download_cap_exceeded` limit; no cap was raised. The local
full-data/restore/SQLite checks remain applicable to the identical repository.

Only after validating the new prefix were all versions under `vps-prod/` and
`vps-hostkey-hermes/` deleted. This was explicit whole-repository retirement,
not deletion of shared packs inside a repository still in use. An independent
Mac repository and its verification receipt were retained at the time.

Hetzner's `/etc/restic/env` now points to the canonical `vps-hetzner-prod`
prefix; its daily timer remains enabled with the narrower legacy source scope.
Hermes backup scheduling is disabled, and inventory sets `backup_enabled: false`.
`30-backup.yml` ends that host before setup, init or run tasks, even with tags.
The November cleanup retired the previous Hermes repository. Enabling a scheduled Hermes backup requires a reviewed scope and an operator decision.
Application data on the VPS hosts was not removed or changed.

## Existing backup contract

The original Hetzner job is `/usr/local/bin/vps-backup.sh`, installed from
`30-backup.yml`. It uses root-only `/etc/restic/env`, restic and Backblaze B2.
The deployed legacy job runs daily at 02:00 UTC with tag `vps-prod`, backing up
`/opt/maxtg-bridge/data`, `/opt/openclaw/workspace` and
`/opt/obsidian-vault/wiki`. Its retention is seven daily, four weekly and
three monthly snapshots. This legacy scope does not cover all current apps.

The manual refresh is separate from that timer. It includes the active Hetzner
projects (`maxtg-bridge`, `fluentloop-bot`, `ghostroute-console`, `stealth`),
their container mounts, retained workspace/wiki, host `/etc`, local management
scripts, monitor state and the SSH user's access/configuration directories.
Credentials and application configuration belong only in the encrypted backup.
Container inspection, package inventory and image references support recovery;
Docker image layers, the OS disk and provider settings are not included.
The procedure below applies to the primary VPS manual refresh.

## Create and verify before deleting

1. Query snapshots read-only through the SSH helper, loading `/etc/restic/env`
   inside a root shell. Save raw metadata only in ignored private reports.
   Record the full ID of the exact snapshot being replaced. Never infer that
   "old" means every historical snapshot or every repository in the bucket.
2. Review the source paths, mounted volumes, available disk space and
   `restic backup --dry-run`. Confirm that no backup/prune is already running.
3. Create a private staging tree under `/var/backups/vps-management/refresh-<UTC>`.
   Copy selected inputs into `root/` preserving their original hierarchy and
   metadata. Exclude live SQLite WAL/SHM files. Modify only this staging tree.
4. Replace staged copies of the five live SQLite databases using the SQLite
   backup API from read-only source connections: bridge, MAX session,
   Fluentloop, Console and routing Xray database. Run `PRAGMA integrity_check`
   on each closed copy. Fail the refresh if any active database fails.
   Historical application rollback DBs remain byte-for-byte archives; do not
   claim they passed the live database tests. An unreadable historical MAX
   session backup was found during the November refresh and retained as-is.
5. Write a manifest of relative paths, sizes and SHA-256 hashes, plus the live
   database check list. Backup the staged tree with explicit host alias and
   tags `vps-hetzner-prod` and `manual-refresh-<date>`. Do not invoke the legacy
   job here: it also performs retention before the Mac restore test.
6. Run cloud `restic check --read-data`. Create an independent encrypted restic
   repository on the Mac, outside Git and sync folders, under
   `~/vps-backups/hetzner/<date>/restic`. Use credentials from Vault in process
   memory/environment; keep passwords out of command arguments and files.
   Initialize with `--copy-chunker-params`, then `restic copy` the exact new
   snapshot using the cloud repository as `RESTIC_FROM_REPOSITORY`.
7. Run local `restic check --read-data`, restore the copied snapshot into a
   private temporary directory with `--verify`, compare every manifest entry
   by size and SHA-256, and repeat live SQLite integrity checks. Keep a local
   verification receipt alongside the encrypted repository.
8. Only after all checks pass, review `restic forget <old-full-id> --dry-run`,
   verify that it selects precisely the recorded old snapshot, then forget
   that ID and prune unreferenced data. Never delete B2 pack objects directly.
   Re-list snapshots and confirm the new one remains and other old IDs survive.
9. Compare persistent container image/start/restart values before and after;
   run the host verification gate. Delete only this task's remote staging tree
   and decrypted Mac restore-test tree. Keep the encrypted Mac repository and
   verification receipt, and record IDs/check results in the operations journal.

Check B2 account Caps & Alerts before large read tests: the full cloud check
and Mac copy consume cloud reads. During the November refresh, the full cloud
and local checks passed, but B2 returned HTTP 403 `download_cap_exceeded` on
the additional post-prune check. The post-prune snapshot listing had already
confirmed the new snapshot, removal of the selected old ID and preservation of
the other 21. The coverage table above records the subsequent December check. Account caps were not changed.
See [Backblaze's download error codes](https://www.backblaze.com/apidocs/b2-download-file-by-name).

## Restore contract and limits

The snapshot contains a staging prefix. Restore to an isolated directory first;
the application/host paths are under `<staging-root>/root/`. Use the manifest
to map them to their original locations. Application owners decide the order
and service lifecycle for production recovery; never restore over running apps.

The copy combines a file-level capture with individually consistent SQLite
snapshots. It is not a transaction spanning all five databases or a full
application recovery drill. The restore test verifies stored bytes and database
integrity; it does not prove external credentials, connectivity or business flows.
Archive files can contain older invalid databases, retained for forensic history.

The restic password remains in Vault and must also have an independent operator
recovery copy. An encrypted Mac repository does not solve loss of that password.
The daily legacy job's input scope is unchanged by a manual refresh; restore by the explicit
verified snapshot ID/tag rather than an unqualified `latest` after later timer runs.

For an available local Mac copy, use the repository path and snapshot ID
from its private verification receipt. Start the isolated restore with:

```bash
restic -r <local-restic-repository> restore <verified-snapshot-id> \
  --target <isolated-directory> --verify
```

Restic prompts for the repository password held in Vault. Never place that
password in shell history or restore directly over the Mac's system directories.
