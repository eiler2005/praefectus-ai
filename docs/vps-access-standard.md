# VPS administrative access standard

## Reference architecture

Repository SSH helpers and Ansible use `ssh_private_host` from Vault by default
for both Hetzner and Hermes. Connect the approved Mac to Tailscale, then use
`./ansible/scripts/ssh-vps.sh --host <inventory-host>` or `./verify.sh` normally.
Private access requires the pinned host key and never falls back to WAN.
`VPS_SSH_ROUTE=public` explicitly selects the legacy public endpoint for
owner-approved recovery/service-source use; `default` remains a legacy alias
for that explicit override. It does not bypass host firewall restrictions.

Tailscale is the administrative network for both hosts. Team-managed traffic and
public applications have their own entrypoints. The host ingress policy scopes
administrative OpenSSH to the approved operator Mac. OpenSSH verifies the
operator key and the client pins each host's identity. Provider consoles give
the operator an independent recovery path.

```mermaid
flowchart LR
    Mac[Operator Mac] --> Tailnet[Tailscale]
    Tailnet --> Hermes[Hermes OpenSSH]
    Tailnet --> Hetzner[Hetzner OpenSSH]
    Tailnet -->|Approved Mac only, pinned SSH key| Router
    Console[Provider consoles] --> Hermes
    Console --> Hetzner
    Mac -->|Independent SSH forward| Backup[Hetzner router recovery listener]
    Backup -->|Single allowed destination| Router
    Router -->|Private Tailscale syslog| Logs[Hetzner router archive]
    Router[Home router] -->|Channel M reverse tunnel| Hetzner
    Observer[Hermes Maxgram observer] -->|Scoped SSH check| Hetzner
    Hetzner -->|Signed Maxgram push| Receiver[Hermes firewall and receiver]
    Internet[Application clients] -->|Public HTTPS| Edge[Caddy and owned upstreams]
```

Use the same design on new VPS hosts. Tailscale tracks the operator's device
when its public address changes, so the reference model needs neither a
second VPN interface nor an IP heartbeat. Public exceptions still require an
owner, a source policy and an acceptance test. See the [port map](ports.md).

Each VPS runs a local audit timer that archives SSH event counts, Fail2ban
status and exposure changes, and an external reachability watchdog. The
[security audit runbook](runbooks/security-audit.md) documents the 90-day
archive and where to inspect original authentication events.

## Required controls

- Operators use ordinary OpenSSH over a private network, with a named
  non-root account, an individual key, and sudo. Automation uses its own
  keys and only the SSH permissions it needs.
- Pin and verify the SSH server host key before first use. Keep connection
  coordinates and trusted source addresses in encrypted Vault.
- Effective sshd policy disables direct root login, password authentication
  and keyboard-interactive authentication. Verify the full configuration
  and any user or listener overrides before reloading SSH.
- Disable X11 forwarding and limit SSH authentication to three attempts per
  connection after checking workflow dependencies and confirming that the
  operator and automation clients use their intended keys.
- Limit the private network to the approved administrative devices and ports.
  On a tailnet with broad grants, enforce the host-side ingress policy before
  opening Tailscale ingress. Verify its ordering at boot and before Docker
  DNAT. Keep a working Fail2ban SSH jail while a WAN listener is in use.
- Record an independent recovery route and test it before cutting over.
  Migrate deployment and service clients first. Remove WAN SSH rules for IPv4
  and IPv6 after verifying the private route and all dependencies. For any
  public exception, document its owner, source scope and acceptance test.
- Document public application entrypoints and their owners. Validate Docker
  publishes and forwarded traffic independently of the host UFW status.

## Rollout and acceptance

Apply to one host at a time. Run `--check --diff` before a mutating playbook and
review the output. Keep a working session available during SSH and firewall
changes. Verify a new private session and sudo, the read-only health gate, the
failure of an unauthorized connection, and any affected service paths. Repeat
the private access and service checks after an approved reboot and from a second
client network. Use the provider console or reverse the last verified change if
access regresses.

Use the [onboarding runbook](runbooks/vps-onboarding.md) for new VPS hosts and
the [SSH migration and recovery runbook](runbooks/ssh-breakglass-bastion.md) for
existing hosts.

## Current fleet rollout

| Host | Deployment status | Remaining acceptance |
|---|---|---|
| Hermes | Administrative SSH is private over Tailscale. The host firewall allows the operator Mac to reach OpenSSH and blocks new WAN SSH connections. Direct root SSH and X11 forwarding are disabled. SSH allows three authentication attempts per connection. Provider console recovery and denial from another tailnet device were verified. A second Mac network and the reboot checks passed. Hostkey InvAPI does not expose a cloud firewall rule editor. | If public IPv6 is provisioned, verify WAN SSH denial from an external IPv6 client. |
| Hetzner | Tailscale is the operator route. The host firewall restricts main WAN SSH to two service addresses in Vault. Direct root SSH is disabled. The operator confirmed Linux console access at the provider. The independent public forwarding-only backup is retained. | Verify the actual work client in Channel A. Review redundant provider firewall allows and rerun WAN acceptance if either service address changes. |

## Public exceptions and verification

| Entry | Owner and scope | Acceptance |
|---|---|---|
| Hetzner main WAN SSH | PraefectusAI owns host ingress. The host applies a final drop for new WAN SSH outside the two source addresses assigned to the router's reverse tunnel and the Hermes Maxgram observer. The provider firewall independently filters ingress. Devices sharing an allowed WAN address still reach the key-only SSH listener. | `99-verify` checks the live allowlist against Vault and its final drop. Test new authenticated connections from both services after a rule change. |
| Hetzner independent router recovery | `router_configuration` owns its separate forwarding-only listener. Its IPv4 ingress remains available for roaming recovery. SSH requires the dedicated key and restricts forwarding to a single router destination. | `99-verify` checks key-only authentication, root denial, the disabled session channel and the forwarding destination. Test `ssh ghostroute-router-backup true` from outside Tailscale. |
| Public HTTPS and ACME | Caddy and its app-owned upstreams. Channel A uses the routing edge. Keep source restrictions on endpoints whose clients are known, such as the Maxgram receiver. See the port map for app ownership. | Validate the running proxy configurations and use the service's named endpoint for TLS and application checks. A TCP listener alone does not validate the routing or login policy. |

The 27 November review validated the running Caddy configurations on both hosts
and confirmed Channel A's active DNS, HTTPS egress and direct-path probes through
the router collector. The Home Reality structure check still reports `CRIT`
when the JSON keys are ordered differently. Structured inspection found both
route branches. The check and the real work-client acceptance remain follow-ups.

Fail2ban is active on both hosts. The SSH jail on each uses a threshold of
three failures in ten minutes and a 24-hour ban. Hetzner uses the native
`nftables` action. Hermes uses `iptables-multiport` with the `nf_tables`
backend. OpenSSH separately limits authentication attempts per connection.

## Router security follow-up

The router upgrade to Merlin `3006.102.9_0` is complete. A backup preceded the
upgrade, and LAN and recovery SSH, Entware, DNS and routing passed the post-boot
checks. AiProtection and Two-Way IPS are enabled.

The router sends system logs privately to a root-only archive on Hetzner.
Delivery, rotation and delivery after rotation passed.
[Security audit runbook](runbooks/security-audit.md#router-logs-on-hetzner)

UPnP was disabled after finding four expired leases for the operator Mac
and zero active mappings. The leases covered Syncthing and NAT-PMP. The
UPnP daemon stopped and the configured Syncthing peer stayed connected.

The Mac uses `ssh ghostroute-router-tailnet` with the existing verified router
host key and individual client key. The router permits its registered tailnet
IPv4 on the SSH port. A fresh Mac session and a denied connection from
Hetzner were verified. The LAN and independent public Hetzner recovery routes
also passed with Tailscale inbound access temporarily blocked. The router
does not advertise routes or act as an exit node.

The Mac opened a new private router SSH session from a second network while
the direct LAN route was unavailable. The independent public SSH path did
not pass from that network. Private SSH to Hetzner also timed out during
that test. On returning to the home network, both private VPS health gates,
all three router access paths and delivery to the log archive passed.
[Dated rollout results](journal/2026-11.md#2026-11-27--vps-and-router-access)

For WAN SSH retirement, confirm recovery from the intended external networks.
The direct WAN SSH allowlist currently serves the independent Hetzner recovery
route and the approved collector or bastion paths. Migrate and retest these
callers, and obtain operator acceptance of an independent replacement before
retiring the backup. Verify WAN denial, private access, routing channels and
log collection after cutover.

The [port map](ports.md) records the intended watchdog source restriction.
The Maxgram project (`maxtg_bridge`) owns the signed push receiver on Hermes
and the Hetzner push timer. Its observer also initiates a separate read-only
SSH check from Hermes to Hetzner. Preserve that route and the operator's
observer deployment entrypoint when migrating SSH. PraefectusAI owns the
separate VPS-to-VPS reachability watchdog. A dedicated Hermes firewall rule
limits the public Maxgram receiver to the approved Hetzner sender before
Docker DNAT. The sender reached the receiver after installation and a scheduled
push succeeded. A public probe from the operator Mac reached the control
endpoint, received no watchdog response and incremented the receiver firewall
drop counter. The `99-verify` playbook checks the live rule order, the sender
scope against Vault and the service that loads these rules before Docker.

Hostkey documents its [InvAPI firewall scope](https://hostkey.com/documentation/faq/network_settings/).
