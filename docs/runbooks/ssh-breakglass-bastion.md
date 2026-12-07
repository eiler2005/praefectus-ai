# Runbook: SSH break-glass via bastion

Preinstall the independently verified host key for the public and private
destinations and for every bastion in the operator's OpenSSH trust store. The
Ansible inventory and the direct and bastion helpers require host-key
verification on both hops. If verification fails, compare the pinned key
against the provider console or an already authenticated session before
updating the trust store.

The [stock SSH KEX drop-in](../../ansible/files/ssh-hybrid-kex.conf) restricts
stock Ubuntu management SSH to the hybrid SNTRUP/X25519 spelling supported by
both managed releases. Qualify each stock listener independently. Before
installing the drop-in, prove a fresh connection with the exact KEX, test the
other route to the router, and check remaining stock SSH clients, including
the Console loopback and Channel M outer transport where applicable. Keep an
authenticated shell and arm a timed rollback that removes only this drop-in
and reloads the daemon. Verify `sshd -t`, effective `sshd -T -C` and a fresh
management session. Verify that a client offering only classic Curve25519 is
rejected before cancelling the rollback. This policy leaves stock host
signatures and the separate composite listeners as configured.

For everyday administration, connect Tailscale on the approved Mac and open
a fresh, host-key-pinned SSH session from the repository root.

```bash
VPS_SSH_ROUTE=private ./ansible/scripts/ssh-vps.sh --host vps-hetzner-prod
VPS_SSH_ROUTE=private ./ansible/scripts/ssh-vps.sh --host vps-hostkey-hermes
```

Both commands continue to use the same private address after a change of
Wi-Fi. If the tailnet is unavailable, the provider console gives direct Linux
access. A bastion can reach the same VPS SSH daemon where its source has an
approved WAN exception. The dedicated Hetzner forwarding listener leads to
the router. [Access standard](../vps-access-standard.md)

## Move operator SSH to a private network

Run the SSH routing regressions locally before changing the live endpoint.

```bash
python3 -m unittest discover -s tests -p 'test_ssh_route.py' -v
```

For a new VPS, use a trusted bootstrap session or the provider console.
Enrol the operator's Mac and the VPS in the existing Tailscale network.
Keep the existing OpenSSH account, key and port. For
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

Both managed hosts enforce a dedicated nftables policy. It permits new IPv4
connections from the selected Mac to the VPS SSH port. Hetzner also permits
private syslog from the registered router. It drops other new packets on `tailscale0`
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
fails, re-enable Shields Up from the provider console or held bootstrap session. Re-run the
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

## Recovery ladder

1. Test a fresh private SSH session from the approved Mac. Record which
   host and client network failed. Test the host's expected public HTTPS
   service separately to check whether the failure is confined to SSH.
2. Use the provider console to inspect Tailscale, SSH, the host filters and
   recent authentication logs. For Hermes the console is the recovery path
   when private SSH fails.
3. For a host with an approved bastion route, verify the bastion source
   against that host's policy and use the checks below. A TCP connection
   that times out during banner exchange still needs an SSH authentication
   test before it can be counted as a working path.

## VPN and firewall requirement

The approved Mac is identified by its private tailnet address across home,
office and mobile networks. Hetzner's main WAN exceptions identify the fixed
service sources recorded in Vault. Use the [firewall procedure](../firewall.md)
to check a change to one of those sources. Keep the provider console available.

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

Then open a fresh private session and run the health gate on the affected
host. For example, on Hermes use the following commands.

```bash
VPS_SSH_ROUTE=private ./ansible/scripts/ssh-vps.sh --host vps-hostkey-hermes true
VPS_SSH_ROUTE=private ./verify.sh --limit vps-hostkey-hermes
```
