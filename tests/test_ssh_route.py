"""Check the SSH helper and Ansible inventory against an isolated Vault fixture."""

import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import unittest

import jinja2
import yaml


ROOT = Path(__file__).resolve().parents[1]
HOST = "vps-hostkey-hermes"
DEFAULT_HOST = "wan.example.invalid"
PRIVATE_HOST = "vpn.example.invalid"


class SSHRouteTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.ansible = self.root / "ansible"
        for relative in ("scripts/ssh-vps.sh", "scripts/vault-get.sh",
                         "inventory/production.yml", "ansible.cfg"):
            target = self.ansible / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / "ansible" / relative, target)

        self.vault = self.ansible / "group_vars/all/vault.yml"
        self.vault.parent.mkdir(parents=True)
        self.write_vault()
        binaries = self.root / "bin"
        binaries.mkdir()
        vault_stub = binaries / "ansible-vault"
        vault_stub.write_text('#!/bin/bash\ncat "${@: -1}"\n')
        ssh_stub = binaries / "ssh"
        ssh_stub.write_text('#!/bin/bash\nprintf "%s\\n" "$@"\n')
        for program in (vault_stub, ssh_stub):
            program.chmod(0o700)

        self.env = os.environ.copy()
        for name in ("VPS_TARGET", "VPS_SSH_ROUTE", "VAULT_PASS_FILE"):
            self.env.pop(name, None)
        for name in tuple(self.env):
            if name.startswith("ANSIBLE_"):
                self.env.pop(name)
        self.env["PATH"] = str(binaries) + os.pathsep + os.environ["PATH"]
        self.env["VAULT_PASS_FILE"] = str(self.root / "unused")
        self.env["ANSIBLE_VAULT_PASSWORD_FILE"] = str(self.root / "fixture-pass")
        (self.root / "fixture-pass").write_text("fixture-only\n")

    def write_vault(self, private=True):
        lines = ["vault_vps_hosts:", f"  {HOST}:", f"    ssh_host: {DEFAULT_HOST}",
                 "    ssh_user: operator", "    ssh_port: 2201",
                 "    ssh_key: /nonexistent/fixture-key"]
        if private:
            lines.append(f"    ssh_private_host: {PRIVATE_HOST}")
        self.vault.write_text("\n".join(lines) + "\n")

    def ssh(self, route=None):
        env = self.env.copy()
        if route is not None:
            env["VPS_SSH_ROUTE"] = route
        return subprocess.run(
            [self.ansible / "scripts/ssh-vps.sh", "--host", HOST, "true"],
            env=env, text=True, capture_output=True, timeout=15,
        )

    def ansible_assert(self, route, conditions):
        if not shutil.which("ansible"):
            self.skipTest("Ansible CLI is required for inventory tests")
        return subprocess.run(
            ["ansible", HOST, "-m", "ansible.builtin.assert", "-a",
             json.dumps({"that": conditions})],
            cwd=self.ansible, text=True, capture_output=True, timeout=30,
            env={**self.env, "VPS_SSH_ROUTE": route,
                 "ANSIBLE_SSH_HOST_KEY_CHECKING": "False"},
        )

    def assert_route(self, route, host, strict):
        result = self.ansible_assert(route, [
            f"ansible_host == '{host}'",
            f"(ansible_ssh_host_key_checking | bool) == {str(strict).lower()}",
        ])
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_ssh_default_route_preserves_port_and_command(self):
        result = self.ssh()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout.startswith("-p\n2201\n"))
        self.assertTrue(result.stdout.endswith(f"operator@{PRIVATE_HOST}\ntrue\n"))
        self.assertIn("StrictHostKeyChecking=yes", result.stdout.splitlines())

    def test_ssh_explicit_public_route(self):
        result = self.ssh("public")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout.endswith(f"operator@{DEFAULT_HOST}\ntrue\n"))

    def test_ssh_private_route_requires_host_key_checking(self):
        result = self.ssh("private")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("StrictHostKeyChecking=yes", result.stdout.splitlines())
        self.assertTrue(result.stdout.endswith(f"operator@{PRIVATE_HOST}\ntrue\n"))

    def test_ssh_missing_private_address_fails_without_public_fallback(self):
        self.write_vault(private=False)
        for route in (None, "private"):
            with self.subTest(route=route):
                result = self.ssh(route)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")
                self.assertIn("ssh_private_host", result.stderr)

    def test_ssh_rejects_unknown_route(self):
        result = self.ssh("typo")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")

    def test_ansible_default_route(self):
        self.assert_route("default", DEFAULT_HOST, strict=False)

    def test_ansible_unset_route_is_private(self):
        self.assert_route("", PRIVATE_HOST, strict=True)

    def test_ansible_public_route(self):
        self.assert_route("public", DEFAULT_HOST, strict=False)

    def test_ansible_private_route_forces_host_key_checking(self):
        self.assert_route("private", PRIVATE_HOST, strict=True)

    def test_ansible_missing_private_address_fails_without_public_fallback(self):
        self.write_vault(private=False)
        result = self.ansible_assert("private", ["ansible_host is defined"])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("ssh_private_host", result.stdout + result.stderr)


class PrivateSSHPolicyTests(unittest.TestCase):
    def check_policy(self, root="no", shields="false", jail="up", max_tries=3, x11="no",
                     backup=False, permitopen="router.example.invalid:22"):
        playbook = ROOT / "ansible/playbooks/99-verify.yml"
        class PlaybookLoader(yaml.SafeLoader):
            pass

        PlaybookLoader.add_constructor("!unsafe", yaml.SafeLoader.construct_scalar)
        tasks = yaml.load(playbook.read_text(), Loader=PlaybookLoader)[0]["tasks"]
        command = next(task["ansible.builtin.raw"] for task in tasks
                       if task["name"] == "verify | private administration policy")
        renderer = jinja2.Environment()
        renderer.filters["bool"] = bool
        command = renderer.from_string(command).render(
            private_admin_ssh_no_x11=True, private_admin_ssh_max_auth_tries=3,
            private_admin_forwarding_backup=backup,
        )
        with tempfile.TemporaryDirectory() as directory:
            binary = Path(directory)
            sudo = binary / "sudo"
            sudo.write_text(
                '#!/bin/sh\n'
                'shift\n'
                'case "$1:$2" in\n'
                '  /usr/sbin/sshd:-t) exit 0 ;;\n'
                '  /usr/sbin/sshd:-T)\n'
                '    if [ "$3" = -f ]; then\n'
                '      printf "%s\\n" "allowusers recovery" "permitrootlogin no" "passwordauthentication no"\n'
                '      printf "%s\\n" "kbdinteractiveauthentication no" "pubkeyauthentication yes" "permittty no"\n'
                '      printf "%s\\n" "allowtcpforwarding local" "allowagentforwarding no" "gatewayports no" "x11forwarding no"\n'
                '      printf "%s\\n" "port 2222" "maxsessions 0" "forcecommand /usr/sbin/nologin"\n'
                '      printf "%s\\n" "permitopen $TEST_PERMITOPEN"\n'
                '      exit 0\n'
                '    fi\n'
                '    printf "%s\\n" "permitrootlogin $TEST_ROOT" '
                '"passwordauthentication no" "kbdinteractiveauthentication no" "pubkeyauthentication yes" '
                '"maxauthtries $TEST_MAX_TRIES" "x11forwarding $TEST_X11" ;;\n'
                '  tailscale:debug) printf \'"ShieldsUp": %s\\n\' "$TEST_SHIELDS" ;;\n'
                '  nft:list) echo \'iifname "tailscale0" counter packets 0 bytes 0 drop\' ;;\n'
                '  fail2ban-client:status) test "$TEST_JAIL" = up ;;\n'
                '  *) exit 42 ;;\n'
                'esac\n'
            )
            systemctl = binary / "systemctl"
            systemctl.write_text('#!/bin/sh\nif [ "$1" = show ]; then echo praefectus-tailnet-ssh.service; fi\n')
            for program in (sudo, systemctl):
                program.chmod(0o700)
            result = subprocess.run(
                ["bash", "-c", command], text=True, capture_output=True, check=True, timeout=10,
                env={**os.environ, "PATH": str(binary) + os.pathsep + os.environ["PATH"],
                     "SSH_CONNECTION": "192.0.2.1 12345 192.0.2.2 22",
                     "TEST_ROOT": root, "TEST_SHIELDS": shields, "TEST_JAIL": jail,
                     "TEST_MAX_TRIES": str(max_tries), "TEST_X11": x11,
                     "TEST_PERMITOPEN": permitopen},
            )
            return result.stdout.splitlines()

    def test_approved_policy_passes(self):
        self.assertEqual(self.check_policy(), [
            "OK effective SSH authentication", "OK effective SSH authentication",
            "OK tailnet ingress guard", "OK Fail2ban sshd jail",
        ])

    def test_policy_detects_root_shields_and_fail2ban_drift(self):
        self.assertEqual(self.check_policy(root="without-password", shields="true", jail="down"), [
            "FAIL effective SSH authentication", "FAIL effective SSH authentication",
            "FAIL tailnet ingress guard", "FAIL Fail2ban sshd jail",
        ])

    def test_policy_detects_authentication_limit_and_x11_drift(self):
        for drift in ({"max_tries": 6}, {"x11": "yes"}):
            with self.subTest(drift=drift):
                self.assertEqual(self.check_policy(**drift)[:2], [
                    "FAIL effective SSH authentication", "FAIL effective SSH authentication",
                ])

    def test_forwarding_backup_requires_a_specific_target(self):
        self.assertEqual(self.check_policy(backup=True)[-1], "OK forwarding-only SSH backup policy")
        self.assertEqual(self.check_policy(backup=True, permitopen="any")[-1],
                         "FAIL forwarding-only SSH backup policy")

    def test_wan_service_guard_rejects_unexpected_source(self):
        class PlaybookLoader(yaml.SafeLoader):
            pass

        PlaybookLoader.add_constructor("!unsafe", yaml.SafeLoader.construct_scalar)
        playbook = ROOT / "ansible/playbooks/99-verify.yml"
        tasks = yaml.load(playbook.read_text(), Loader=PlaybookLoader)[0]["tasks"]
        command = next(task["ansible.builtin.raw"] for task in tasks
                       if task["name"] == "verify | WAN SSH blocking policy")
        renderer = jinja2.Environment()
        renderer.filters.update(bool=bool, quote=shlex.quote, to_json=json.dumps)
        command = renderer.from_string(command).render(
            private_admin_wan_ssh_service_only=True,
            vault_hetzner_wan_ssh_service_sources={"channel_m": "192.0.2.3", "observer": "192.0.2.4"},
        )
        with tempfile.TemporaryDirectory() as directory:
            binary = Path(directory)
            sudo = binary / "sudo"
            service = binary / "systemctl"
            sudo.write_text('#!/bin/sh\ncat "$TEST_CHAIN"\n')
            service.write_text('#!/bin/sh\nexit 0\n')
            sudo.chmod(0o700)
            service.chmod(0o700)
            chain = binary / "chain"
            env = {**os.environ, "PATH": str(binary) + os.pathsep + os.environ["PATH"],
                   "TEST_CHAIN": str(chain), "SSH_CONNECTION": "192.0.2.1 12345 192.0.2.2 22"}
            for source, expected in [("192.0.2.4", "OK"), ("192.0.2.5", "FAIL")]:
                with self.subTest(source=source):
                    chain.write_text(
                        'type filter hook input priority mangle; policy accept;\n'
                        'iifname "eth0" tcp dport 22 ct state 0x2,0x4 counter packets 1 bytes 40 accept\n'
                        f'iifname "eth0" ip saddr {{ 192.0.2.3, {source} }} tcp dport 22 counter packets 1 bytes 40 accept\n'
                        'iifname "eth0" tcp dport 22 counter packets 0 bytes 0 drop\n'
                    )
                    result = subprocess.run(["bash", "-c", command], text=True,
                                            capture_output=True, check=True, timeout=10, env=env)
                    self.assertEqual(result.stdout.strip(), f"{expected} WAN SSH service-only policy")


if __name__ == "__main__":
    unittest.main()
