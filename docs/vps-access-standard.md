# VPS administrative access standard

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
| Hetzner | Main WAN SSH is source-allowlisted. Direct root SSH is disabled. The operator Mac reached private SSH with sudo before and after reboot, and a second tailnet peer was denied. The operator confirmed Linux console access at the provider. The forwarding-only router backup passed a direct end-to-end session. The Channel M tunnel reconnected and MAX reported its expected egress. | Test Channel A from the work client. Finish assigning WAN SSH sources to their consumers before narrowing host and provider rules. |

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
