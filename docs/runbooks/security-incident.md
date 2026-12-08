# Runbook: VPS bot traffic and suspected compromise

## Recognize the signals

Automated scanners enumerate public ports, probe SSH with common account names,
try stolen credentials and look for exposed web administration and database
services. A flood of SSH pre-authentication events or Fail2ban bans indicates
probing. An unexplained successful login, changed authorized key, unexpected
privileged process or container, or unexplained outbound traffic warrants
immediate investigation. Check application logs for public services as well as
SSH logs. Both sources can have retention gaps.

Docker-published ports can be reachable through forwarding rules even when
UFW appears to block them. Treat an unexpected public listener as an exposure
incident and coordinate containment with the application owner.
[Docker firewall documentation](https://docs.docker.com/engine/network/packet-filtering-firewalls/#docker-and-ufw)

## 1. Triage and preserve evidence

Confirm an independent recovery path through the provider console. Record
the time and observed symptoms. Compare successful logins, key fingerprints,
listeners, containers, scheduled jobs and outbound connections against known
workloads. Use a trusted workstation and keep collected evidence private.

Read-only checks on the VPS include:

```bash
sudo journalctl --since '24 hours ago' --no-pager \
  SYSLOG_IDENTIFIER=sshd SYSLOG_IDENTIFIER=sshd-session SYSLOG_IDENTIFIER=sshd-auth
sudo fail2ban-client status sshd
sudo ss -lntup
sudo ss -tnp state established
sudo docker ps
systemctl list-timers --all
who
```

Preserve journal and rotated auth logs, application and provider access logs,
and relevant process or connection evidence. If available, capture a provider
snapshot for offline analysis. Capture volatile evidence before power-off or
destructive cleanup where feasible. If harm is ongoing, prioritize containment
and capture whatever evidence is available. Coordinate with the provider or
application owner as needed.
[CISA incident response playbooks](https://www.cisa.gov/sites/default/files/2024-08/Federal_Government_Cybersecurity_Incident_and_Vulnerability_Response_Playbooks_508C.pdf)

## 2. Contain confirmed or active compromise

Use an approved provider firewall or rescue network to isolate affected ingress
and egress. Preserve a tested recovery path. Coordinate the impact on public
services, deployment automation and peer hosts. Apply changes from a trusted
environment and check that the isolation applies to forwarded Docker traffic.

From a clean workstation, revoke or rotate credentials the affected host could
read or use. Include SSH keys, API or registry tokens, and backup credentials
within the incident scope. Preserve access to encrypted recovery snapshots
during rotation and test restore access. Verify replacement access before
removing a legitimate operator's last key.

Revoking an SSH key prevents subsequent authentication. Existing sessions and
forwarded channels can continue, including sessions moved into their own scope
by PAM. Identify the affected session from authentication and connection
evidence, close it individually, and recheck both the socket and the session
while keeping independent recovery access. In a drill use a separate loopback
listener and a disposable key. Prove a new connection fails after revocation
and that the old session closes after targeted termination.

## 3. Recover and validate

For root-level compromise or uncertain host integrity, rebuild from a trusted
image and restore vetted data from known-good backups. Preserve the affected
host or snapshot for analysis. Identify and close the entry point, patch the
affected services, install clean credentials and apply the
[VPS access standard](../vps-access-standard.md).

Before returning traffic, verify administrative access, the health gate,
expected service routes and negative reachability checks. Review logs for
recurrence. Record the timeline, evidence location, scope, containment,
recovery outcome and open actions. Publish only a sanitized summary in the
project journal. Keep raw logs, addresses, credentials and forensic snapshots
in private operator storage.

For recurring reviews, use the [scheduled VPS security audit](security-audit.md).
