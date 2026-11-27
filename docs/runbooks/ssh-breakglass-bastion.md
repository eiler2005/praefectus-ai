# Runbook: SSH break-glass via bastion

Use this path when direct VPS SSH accepts TCP but does not return an SSH banner:

```
Connection timed out during banner exchange
```

This is a backup route to the same VPS `sshd`, reached through an operator-controlled bastion (typically a home router or a separately-administered jump host). It does not bypass host SSH policy, keys, or `AllowUsers` — it only changes the network path.

## Move operator SSH to a private network

Run the SSH routing regressions locally before changing the live endpoint.

```bash
python3 -m unittest discover -s tests -p 'test_ssh_route.py' -v
```

Start with Hermes, where the default SSH endpoint is reachable from the
internet. Enrol the operator's Mac and the VPS in the chosen Tailscale network
or WireGuard tunnel. Keep the existing OpenSSH account, key and port. For
Tailscale, grant only the operator device or identity access to the VPS SSH
port. Use regular OpenSSH over the tailnet, with the separate Tailscale SSH
server disabled. Keep the operator and infrastructure access policy independent
of the public IP of the operator's current network.

For the Ubuntu pilot, preview the signed stable Tailscale repository setup
from the `ansible` directory. Review the preview before approving installation.
The first-run preview checks repository setup. Package installation and
service activation take place on apply.

```bash
ansible-playbook playbooks/41-tailscale-install.yml --limit vps-hostkey-hermes --check --diff
```

After installation, start interactive enrollment from the trusted SSH session.

```bash
sudo tailscale up --accept-dns=false --accept-routes=false --ssh=false --shields-up=true
```

Complete the login in the operator's browser and keep the login link private.
Shields Up blocks new incoming tailnet connections during setup. Review the
network policy for the VPS and verify its SSH port is allowed only from
authorized devices before disabling Shields Up. A narrow grant cannot override
another grant that already allows all sources and ports to the VPS.
The enrollment options retain the host's existing resolver and route policy
and use the existing OpenSSH service for administration.

If the tailnet still has an all-devices rule, the Hermes pilot uses a dedicated
nftables policy on the VPS. The policy permits new IPv4 connections from the
selected Mac to the VPS SSH port. It drops other new packets on `tailscale0`
before destination NAT. The firewall service loads the policy before
`tailscaled` starts.

From the `ansible` directory, set `TAILNET_MAC_LABEL` to the authorized Mac's
Tailscale DNS label and preview the installation.

```bash
ansible-playbook playbooks/43-tailnet-ssh-guard.yml --limit vps-hostkey-hermes \
  -e "tailnet_ssh_mac=$TAILNET_MAC_LABEL" --check --diff
```

After approval, apply with the same target and label. Confirm the rules are
loaded and the loader is enabled before running `sudo tailscale set
--shields-up=false`. Test SSH and sudo over the private route. If that check
fails, re-enable Shields Up from the existing public SSH session. Re-run the
guard with the new device label if replacing the authorized Mac.

Verify that a connection to another listening TCP port through the private
address times out and the drop counter in
`sudo nft list chain inet praefectus_tailnet ingress` increases. From a
different tailnet device, probe the SSH port and expect the same result. Repeat
the private SSH check after the next approved reboot to exercise the systemd
dependency.

1. Keep a working SSH session open and confirm access to the provider console.
   Permit the SSH port on the private interface and populate `ssh_private_host`
   for the target in the encrypted Vault. Keep `ssh_host` for the existing
   endpoint and for consumers that use it for public HTTPS health checks. Verify
   the server host key via the existing trusted connection or provider console
   and register it in `known_hosts` for the private destination.
2. Open a fresh private SSH session from the Mac and test `sudo`. Repeat the
   test from a second available network on the same Mac, then run the health
   gate over the private route.

   ```bash
   VPS_SSH_ROUTE=private ./ansible/scripts/ssh-vps.sh --host vps-hostkey-hermes
   sudo -v
   ```

   ```bash
   VPS_SSH_ROUTE=private ./verify.sh --limit vps-hostkey-hermes
   ```

   The route selection also applies to Ansible and to commands that call
   `ssh-vps.sh`. It requires the private endpoint in Vault and a trusted host key.
   After confirming recovery access, preview the direct root restriction with
   `VPS_SSH_ROUTE=private ansible-playbook playbooks/44-ssh-disable-root.yml
   --limit <inventory-host> --check --diff` from the `ansible` directory.
   Review and apply on one host, then verify a fresh private session and sudo.
   Set `private_admin_ssh_policy: true` in inventory on hosts with the
   Tailscale firewall and root restrictions deployed so the health gate checks
   effective SSH authentication, the ingress guard and the Fail2ban SSH jail.
3. Inventory inbound SSH clients, including scheduled jobs and deployments.
   Before changing Hetzner, coordinate the separate recovery SSH listener and
   the router-owned Channel M reverse tunnel with `router_configuration`.
   Test that the tunnel still re-establishes and the watchdog still works on
   the chosen routes. Retain the provider console as an independent recovery
   path.
4. Once these checks pass, remove the corresponding external SSH allows for
   IPv4 and IPv6 at the host and provider firewalls. Verify from outside the
   private network that the public SSH listeners targeted by the change are
   unreachable. Repeat the private SSH and health checks. If access regresses,
   restore the previous allow rules from the held session or provider console.

Before the permanent WAN change, test a temporary firewall rule with an
automatic rollback timer. Verify an active login through the provider console.
Check that a new private SSH session and sudo work, then probe the public SSH
endpoint from a source that reached it before the test. Confirm the firewall
drop counter increases and that approved public application probes still pass.
Restore the previous policy after the test. Follow up on unclassified SSH
clients before making the rule persistent.

For Hermes, preview the persistent rule from the `ansible` directory. Keep
the provider shell open while applying it.

```bash
VPS_SSH_ROUTE=private ansible-playbook playbooks/46-hermes-private-ssh.yml --check --diff
```

After migrating or confirming every public SSH consumer, apply the same
playbook with `-e hermes_wan_ssh_ready=true`. It arms a five-minute rollback
before loading the firewall. After confirming a fresh private login, sudo,
external SSH blocking and the expected public services, stop
`praefectus-wan-ssh-rollback.timer` from the private session. Leave the timer
armed if any acceptance check fails.

Hetzner uses the same host ingress guard with two exact IPv4 service sources
in `vault_hetzner_wan_ssh_service_sources`. Check Channel M and the Hermes
observer, and test the separate router recovery SSH listener before applying.

```bash
VPS_SSH_ROUTE=private ansible-playbook playbooks/46-hermes-private-ssh.yml \
  -e wan_ssh_target=vps-hetzner-prod --check --diff
```

After reviewing the dry run, apply with `-e wan_ssh_ready=true`. Check a fresh
private session, fresh successful authentications from both allowed sources and
the independent router recovery path before stopping the rollback timer. If a
service source changes, update its scoped Vault entry after verifying ownership.

Review HTTPS and other intentional public services separately using the
[port map](../ports.md) and [ownership matrix](../ownership-matrix.md).
An SSH cutover does not require removing public app or ACME endpoints. Private
admin surfaces can be migrated with their application owners.

## When to use

- Direct `./ansible/scripts/ssh-vps.sh 'true'` fails before authentication.
- `nc -vz <vps_host> 22` succeeds, but SSH never returns the remote banner.
- The bastion is reachable from the current operator network.

For normal maintenance, use the private SSH path where enrolled, or the existing vault-backed SSH path during migration.

## Recovery ladder

Use the smallest working step. Avoid opening many parallel SSH attempts while debugging — they make banner / `MaxStartups` symptoms worse.

1. Check direct access:

   ```bash
   ./ansible/scripts/check-ssh-access.sh
   ```

2. If direct SSH fails, confirm the server is externally alive:

   ```bash
   ping -c 3 <vps_host>
   nc -vz -w 5 <vps_host> 22
   nc -vz -w 5 <vps_host> 443
   ```

   `22/tcp open` plus `Connection timed out during banner exchange` means TCP reaches something, but SSH did not finish pre-auth banner exchange.

3. Check whether your current egress IP is allowed by VPS firewall / provider rules. This matters when switching to a third-party VPN, mobile hotspot, office network, or a new home ISP IP.

4. If the bastion is reachable, use the break-glass path below and inspect `sshd`, disk, memory, failed units, and recent SSH logs.

5. If neither direct nor bastion access works, use the cloud provider's web console / rescue mode.

## VPN and firewall requirement

The VPS SSH port is intentionally allowlisted. When you use a third-party VPN or another new client network, the VPS may see a new source IP. Before relying on that path, add the new source IP to the VPS SSH allowlist and any provider firewall allowlist, then verify:

```bash
./ansible/scripts/ssh-vps.sh 'echo OK'
```

Do not weaken SSH to `Anywhere` for convenience. Keep a second working route (bastion, provider console) before editing firewall rules.

## Required local environment

Set these only in your local shell or a gitignored local env file:

```bash
export VPS_BASTION_HOST="<bastion_host>"
export VPS_BASTION_USER="<bastion_ssh_user>"
# optional:
export VPS_BASTION_PORT="22"
```

Never commit a real bastion host, user, or key material.

`VPS_BASTION_HOST` can be a LAN address when you are on the trusted LAN, or a remote SSH endpoint managed outside this repo. The bastion must be an operator-controlled host with SSH and forwarding support.

## Quick checks

Check the bastion first:

```bash
ssh -o BatchMode=yes -o ConnectTimeout=8 \
  "${VPS_BASTION_USER}@${VPS_BASTION_HOST}" 'echo BASTION_OK'
```

Then check both direct and bastion access:

```bash
./ansible/scripts/check-ssh-access.sh
```

Or check the VPS through the bastion:

```bash
./ansible/scripts/ssh-vps-via-bastion.sh 'echo OK; uptime; df -h /; free -h'
```

Interactive shell:

```bash
./ansible/scripts/ssh-vps-via-bastion.sh
```

Equivalent raw SSH form:

```bash
ssh \
  -o ControlMaster=no \
  -o ControlPath=none \
  -o BatchMode=yes \
  -o "ProxyCommand=ssh ${VPS_BASTION_USER}@${VPS_BASTION_HOST} -W %h:%p" \
  deploy@<vps_host>
```

Prefer `ssh -W %h:%p` over `nc` in `ProxyCommand`. In practice, a bastion `nc` relay can close the stream after the first short command; `ssh -W` keeps a stable SSH transport.

## Recovery checks after login

Once in, collect host-side state before mutating anything:

```bash
df -h /
free -h
uptime
sudo systemctl status ssh --no-pager --lines=40
sudo journalctl -u ssh -n 120 --no-pager
sudo systemctl --failed --no-pager
```

If `sshd` is alive but direct SSH still hangs before banner, check firewall / provider rules and recent host load. If `sshd` itself is wedged, restart only SSH first:

```bash
sudo sshd -t && sudo systemctl restart ssh
```

Then re-test the direct path:

```bash
./ansible/scripts/ssh-vps.sh 'echo OK'
```

If direct SSH recovers, run the normal health gate:

```bash
./verify.sh
./modules/disk-observatory/bin/disk-report --no-save
```
