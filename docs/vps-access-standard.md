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
| Hermes | Tailscale private SSH is deployed. The host firewall allows the operator Mac to reach OpenSSH and loads before Tailscale. Direct root SSH is disabled and the read-only health gate checks for configuration drift. The public SSH path serves as recovery during migration. | Attribute remaining WAN SSH clients, verify independent provider recovery and a second client network, then close WAN SSH. Test another tailnet device and the next approved reboot. |
| Hetzner | Main SSH is source-allowlisted. Recovery SSH and Channel M have separate routing-owned dependencies. Channel A uses the public HTTPS edge. | Verify operator and router routes with their owners before moving SSH. Exercise the Channel A client and Channel M reconnect after the cutover. |

The [port map](ports.md) records the intended watchdog source restriction.
Hetzner can connect to the Hermes watchdog receiver. An independent negative
test is required to confirm its effective external scope.
