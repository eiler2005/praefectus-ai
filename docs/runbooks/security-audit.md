# Scheduled VPS security audit

The operator reviews every managed VPS on the cadence below and records the
time window, status, findings and next actions. Use the
[administrative access standard](../vps-access-standard.md) to assess drift.

| When | Review | Evidence |
|---|---|---|
| Weekly, before log cleanup | Check retained SSH journal coverage, failed attempts, invalid users, successful logins and Fail2ban. Compare the window with the previous review. Run the health gate and check for new listeners or Docker bindings. | Journal coverage and counts, unexplained successful logins, SSH jail status, host check results and port changes. |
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

Use a control-machine reminder for the weekly review. An eventual automated
collector should produce local, sanitized counts and drift checks. For alerts,
prioritize unexplained successful logins, key changes, broken security controls
and exposure drift over raw counts of rejected bot probes.
