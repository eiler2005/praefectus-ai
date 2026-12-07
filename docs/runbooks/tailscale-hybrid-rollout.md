# Tailscale hybrid key exchange on managed VPS

Tailscale 1.106 or later negotiates hybrid key exchange when both peers run a
compatible release. A pair with an older member continues to work with the
classical exchange. An upgraded package or a successful ping on its own does
not prove that a particular pair has upgraded. The SSH session across that
network separately negotiates its own exchange and host authentication.
[Tailscale protocol update](https://tailscale.com/blog/pqc-key-exchange)

On 2026-12-07 both managed VPS nodes reported 1.106.4 and were running.
From the upgraded Mac App Store client, fresh connectivity to both VPS nodes
passed and `tailscale status --json` showed `Protocol: wg-v1-ts-pqh-v1`
for both peers. Record that protocol for each pair under review.
[Tailscale 1.106.4 release notes](https://tailscale.com/changelog)

## Qualify one node

1. Establish a fresh administrative session on a path independent of the target
   node's Tailscale daemon. Use approved direct SSH or the provider's recovery
   console. Verify host identity and confirm that the recovery path can act on
   the target service. Keep that session available throughout the upgrade.
2. Record the installed package and active service. Use the signed stable
   package repository for the candidate. Confirm the exact previous package
   can be installed from a trusted source and simulate rollback. A cached file
   with a similar name is insufficient.
3. Simulate installing the exact candidate. The package transaction should
   upgrade only Tailscale. If it removes a package, adds unrelated upgrades
   or needs an OS reboot, schedule that change separately.
4. Record fresh tailnet connectivity and the application checks that depend
   on the node. Include log ingestion, approved management checks and any
   restricted collector access. Record current node identity in the private
   audit record without exporting a state file or printing credentials.

## Apply and verify

Upgrade via the existing package and service owner. Preserve the node identity
and access policy. From two fresh sessions, confirm independent access and
tailnet access. Check the service is active, the package and client report the
expected release, dependent services work, and the intended peer is running
a compatible version. Keep both SSH handshakes and the Tailscale protocol scope
separate in the audit evidence. Update one node at a time.

If the node fails to rejoin or an application check fails, use the independent
session and the reviewed rollback package. Recheck connectivity and service
ownership before proceeding. Keep the rollout paused while independent access
or the rollback package is unavailable. Use the existing
[security audit runbook](security-audit.md) for private evidence handling.
