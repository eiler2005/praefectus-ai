# Scheduled VPS security audit

The operator reviews every managed VPS on the cadence below and records the
time window, status, findings and next actions. Use the
[administrative access standard](../vps-access-standard.md) to assess drift.

## Server-side archive

Each managed VPS saves one root-only JSON report per UTC day under
`/var/log/praefectus-security-audit/YYYY-MM-DD.json`. The daily systemd timer
captures the previous seven days of SSH events, Fail2ban status, and changes
in listeners and Docker publications. Reports are retained for 90 days.
The archive works while the Mac is offline and requires no Telegram credentials.
The same report records the installed and candidate OpenSSH and Tailscale
versions from the local APT index and the pending-reboot marker. The collector
does not refresh indexes or install packages. Review candidate versions against
current vendor security notices and check index freshness before drawing a
patch-status conclusion.
The host health gate checks that the timer is enabled and active, that the last
service run did not fail, and that a private report was written in the last
26 hours. A failed check appears in both local health reports.

```bash
# From a private SSH session on the VPS
sudo ls -lt /var/log/praefectus-security-audit/
sudo cat /var/log/praefectus-security-audit/YYYY-MM-DD.json
systemctl list-timers praefectus-security-audit.timer
sudo journalctl -u praefectus-security-audit.service -n 25 --no-pager
sudo tail -n 30 /var/log/vps-monitor.log /var/log/vps-external-watchdog.log
```

Use increases in `rejected`, `invalid_user`, and `preauth` to spot probing.
These counters can overlap. Investigate unexplained successful logins,
unexpected changes in exposed services, and an inactive Fail2ban jail. SSH
source addresses and key fingerprints stay in the original SSH journal. Raw
entries follow the separate journal retention policy, so save evidence promptly
when investigating an incident. Daily reports cover overlapping windows.

Install or update the archive with `ansible/playbooks/21-security-audit.yml`
through private SSH. Preview with `--check --diff`, then apply one host at a time.
The playbook starts a collection before returning. Verify the newest report
and run `./verify.sh --limit <inventory-host>` from the control machine.

The collector requests only the SSH journal message and journal metadata. It
allows up to two minutes for the journal query and publishes the JSON only
after all checks finish. If collection fails, inspect the service journal and
review the original SSH records for the affected dates while they are retained.
After recovery, resume the archive at the current date and record missed dates
in the review. Listener and Docker snapshots describe the time of collection.

## Router logs on Hetzner

The bootstrap snapshot is collected over pinned LAN SSH and transferred to
Hetzner through its private SSH route. It is root-only under
`/var/log/praefectus-router-syslog/bootstrap-*.log`.

Continuous collection uses the router's native syslog over UDP/514 inside
Tailscale. The receiver is a separate rsyslog service with a private bind
address. Both nftables and rsyslog restrict the sender to the approved router
peer. The regular VPS syslog service retains its own configuration. The live
archive is `/var/log/praefectus-router-syslog/router.log`, with daily rotation
and retention of up to 30 days. AiProtection entries are included when Merlin
forwards them in the system log.

The deployed service is `praefectus-router-syslog.service`. A live router
marker was recovered from the rotated archive and a new marker reached the
active file after rotation. Use incoming timestamps and the coverage of the
retained files when reviewing SSH failures or firewall events. Compare any
successful administrative sessions with expected access and review the Merlin
AiProtection history separately for events absent from syslog.

For a suspected router login, look for Dropbear authentication events in
the active and rotated files. Correlate the time, source and key with an
operator session or an approved collector run. The router SSH guard drops
unapproved sources before Dropbear sees them. Its packet counters can reset
when rules are reloaded. Syslog uses UDP, so a gap in the archive leaves
that interval unverified.

```bash
sudo systemctl status praefectus-router-syslog.service
sudo ls -l /var/log/praefectus-router-syslog
sudo tail -n 100 /var/log/praefectus-router-syslog/router.log
sudo find /var/log/praefectus-router-syslog -maxdepth 1 -type f -name 'router.log*' \
  -exec zgrep -ih 'dropbear' {} +
```

After enrolling the router in the same tailnet, verify its identity and set
`vault_router_syslog_peer` in encrypted Vault. Preview and apply
`43-tailnet-ssh-guard.yml` to Hetzner using the approved Mac label, then preview
and apply `22-router-syslog.yml` via private SSH. Verify the listening address,
set the router's remote log server to the private VPS address, and confirm a
test event appears in the archive. Confirm logrotate validation before relying
on continuous collection. The bootstrap snapshot has separate manual retention.

## Audit cadence

| When | Review | Evidence |
|---|---|---|
| Weekly, before log cleanup | Check retained VPS SSH journal coverage, failed attempts, invalid users, successful logins and Fail2ban. On Hetzner, check router log freshness and review router SSH and firewall events. Compare the window with the previous review. Run the health gate and check for new listeners or Docker bindings. | Journal coverage and counts, unexplained successful logins, SSH jail status, router archive coverage, host check results and port changes. |
| Monthly | Reconcile authorized keys and automation accounts with their owners. Review effective SSH settings, cloud firewall and Docker publishing for IPv4 and IPv6. Check security-update history and pending reboots. | Approved key inventory, change approvals, supported package status and follow-up owners. |
| Quarterly | Test access from a second network and test the provider recovery console. Recheck each public exception from both an approved source and an independent source. Review and exercise recovery from a known-good backup. | Successful private and recovery access, positive and negative reachability checks, and date of the restore exercise. |
| After a relevant change or an alert | Repeat the checks for affected paths. Escalate immediately on evidence of unauthorized access or unexpected public reachability of a protected service. | Change reference, confirmed outcome and action owner. |

## Weekly checklist

1. Run `./verify.sh --limit <inventory-host>` from the control machine.
   Select `VPS_SSH_ROUTE=private` for enrolled hosts. Use one host at a time.
2. Check journal coverage and the SSH jail. Run these on the VPS through a
   verified administrative session. Inspect rotated authentication logs, where
   available, to cover any gap in the journal.

   ```bash
   sudo journalctl --list-boots --no-pager
   sudo journalctl --since '7 days ago' --no-pager \
     SYSLOG_IDENTIFIER=sshd SYSLOG_IDENTIFIER=sshd-session SYSLOG_IDENTIFIER=sshd-auth
   sudo fail2ban-client status sshd
   ```

3. Count failed and pre-authentication events separately from successful
   authentications. Several events can come from one attempt. Review
   successful source addresses, accounts and key fingerprints locally against
   the operator and automation inventory. Treat a new source as unexplained
   until its owner or workload confirms it. Fail2ban totals can reset when a
   jail restarts. Record gaps in the retained window.
4. Compare listeners and Docker bindings with the [port map](../ports.md).
   Review the path through the provider firewall and Docker when testing a
   forwarded port. Record the source and expected response for each external
   probe. Check a known reachable service from that source before relying on
   a negative result.
5. File the result under a gitignored path such as
   `reports/private/security-audit/`. Store raw evidence locally with access
   limited to the operator. Keep public journal entries to sanitized findings
   and changes. Preserve logs and follow the [incident runbook](security-incident.md)
   if an authorized key changes unexpectedly, a login cannot be attributed,
   or a protected service is unexpectedly reachable.
6. Review public HTTP access logs with the application or routing owner. Record
   the covered edge, time window, response statuses and missing log sources.
   Confirm HTTP access logging at the layer that terminates HTTP when the
   front proxy only records TCP/TLS events. Use provider traffic graphs or
   security events for a suspected volumetric attack.

Run the read-only collector from the control machine to save a sanitized report
for both reference hosts. It uses the pinned private SSH route, records SSH
event counts and Fail2ban status, and compares listener and Docker publication
fingerprints with the previous report. Review identities and provider firewall
rules separately using the checklist above.

```bash
python3 modules/security-audit/bin/security-audit.py --save
```

On macOS the following command installs a user LaunchAgent for Mondays at
10:00 local time. It takes effect on the next login and requires a logged-in
control machine with Tailscale and non-interactive access to the SSH key and
Vault credentials. Reports are saved under `reports/private/security-audit/`.

```bash
python3 modules/security-audit/bin/security-audit.py --install-macos-weekly
```

For alerts, prioritize unexplained successful logins, key changes, broken
security controls and exposure drift over counts of rejected bot probes.
