# VPS firewall rules

## Administrative ingress

The host applies nftables rules to new SSH connections. UFW defaults to
denying incoming traffic. Review the host rules, Docker publications and
provider rules together when checking external exposure. Approved device
and service addresses are stored in Vault.

| Destination | Allowed source and purpose |
|---|---|
| Private SSH on both VPS hosts | Operator Mac on `tailscale0`, using its SSH key and a pinned server key |
| Main WAN SSH on Hermes | New WAN connections are dropped |
| Main WAN SSH on Hetzner | Two fixed IPv4 service sources for Channel M and the Hermes observer. Other new WAN connections are dropped, including IPv6. |
| Separate Hetzner router recovery listener | Public IPv4, dedicated SSH key and forwarding restricted to the router |
| Hetzner private syslog receiver | UDP/514 from the registered router peer to the Hetzner tailnet IPv4 address |

The [access standard](vps-access-standard.md) records owners and acceptance
checks for these rules. The [port map](ports.md) covers application exposure.

---

## Rationale

| Port | Protocol | Why open | Owner |
|---|---|---|---|
| 80 | TCP | HTTP → HTTPS redirect, ACME challenge | application owner (reverse proxy) |
| 443 | TCP | HTTPS + multiplexed protocols on 443; GhostRoute Console can also be served by host/SNI on standard HTTPS | application owner / routing project |
| 2087 | TCP | Dedicated admin console HTTPS listener (configured public Console path) | application owner / routing project |
| 21027 | UDP | Syncthing discovery protocol | PraefectusAI |
| 22000 | TCP+UDP | Syncthing peer sync (control machine ↔ VPS) | PraefectusAI |
| 53 | TCP+UDP | **DENY IN** — VPS must never serve as a public DNS resolver | PraefectusAI |
| 15353 | TCP+UDP | Internal DNS resolver — only reachable from a defined Docker bridge | application owner |
| 18057 | TCP | Channel M reverse MAX egress listener — reachable only from the compose Docker bridge; not a UFW public allow | router_configuration / maxtg_bridge |
| 443, 53 | OUT | Outbound HTTPS and DNS — needed for apt, restic backups, ACME | PraefectusAI |

### Non-UFW host rules

Channel M reverse MAX egress installs a narrow host-level `iptables` INPUT allow
for the compose Docker bridge subnet to reach the Docker bridge gateway on
`18057/tcp`. This rule is managed by `router_configuration` through:

- `/usr/local/sbin/channel-m-reverse-firewall.sh`
- `channel-m-reverse-firewall.service`
- `channel-m-reverse-firewall.timer`
- `/usr/local/sbin/channel-m-reverse-listener-watchdog.sh`
- `channel-m-reverse-listener-watchdog.service`
- `channel-m-reverse-listener-watchdog.timer`

It must stay bridge-scoped. Do not add `18057/tcp` to public UFW rules or cloud
firewall rules. The listener watchdog removes stale SSH reverse listeners that
remain bound but no longer forward back to the home router.

---

## What's intentionally **not** open via UFW

| Port | Service | Why closed |
|---|---|---|
| 8384 | Syncthing Web UI | `127.0.0.1` only; access via SSH tunnel |
| 9100 | `node_exporter` (future) | `127.0.0.1` only |
| 4444 | GhostRoute Channel D | Home-router WAN listener only; never a VPS UFW/cloud-firewall allow |
| Application APIs | each application's HTTP/RPC | `127.0.0.1` only; routed via reverse proxy if exposed |

---

## Verify the live policy

Run these read-only checks in a private VPS session or the provider console.

```bash
sudo ufw status verbose
sudo nft list chain inet praefectus_tailnet ingress
sudo nft list chain inet praefectus_wan_ssh ingress
```

### SSH allowlist and VPN changes

When the Mac changes networks, keep Tailscale connected and test a fresh
session with `VPS_SSH_ROUTE=private ./ansible/scripts/ssh-vps.sh --host <inventory-host> true`.
The WAN allowlist tracks service egress addresses. If one of those addresses
changes, confirm its owner, update its Vault entry and repeat its service test.

---

## Emergency access

Use the provider's Linux console when private SSH fails. Check Tailscale,
the SSH daemon and the two nftables chains above. Use the console or a
held session to restore the last verified scoped rule with UFW active.
Confirm a fresh private login before ending the recovery session.
[SSH recovery runbook](runbooks/ssh-breakglass-bastion.md)

---

## maxtg-bridge external watchdog

The observer checks the production bridge by SSH and the bridge sends a
signed push back. The host firewall and applicable provider rules must allow
each leg. Hermes filters the receiver before Docker destination NAT.

| Host | Direction | Rule | Purpose |
|---|---|---|---|
| production | inbound | TCP 22 from observer `/32` | SSH probe (pinned to a read-only forced command) |
| production | outbound | TCP 18151 to observer `/32` | push dead-man's switch |
| observer | inbound | TCP 18151 from production `/32` | push receiver |

The production host's cloud firewall restricts **outbound** traffic as well, so
the outbound rule is easy to miss: UFW reports `allow (outgoing)` while packets
leave the interface and are dropped upstream. Symptom — timeouts to any port
other than 443, including unrelated hosts.
