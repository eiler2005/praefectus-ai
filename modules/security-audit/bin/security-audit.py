#!/usr/bin/env python3
"""Collect sanitized SSH and network exposure summaries over private SSH."""

import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import subprocess
import sys
from tempfile import NamedTemporaryFile


SSH_EVENTS = {
    'accepted': re.compile(r'^Accepted \S+ for '),
    'rejected': re.compile(r'^Failed \S+ for '),
    'invalid_user': re.compile(r'^Invalid user '),
    'preauth': re.compile(r'\[preauth\]$'),
}
HOSTS = ('vps-hostkey-hermes', 'vps-hetzner-prod')
SERVER_ARCHIVE = Path('/var/log/praefectus-security-audit')
ARCHIVE_RETENTION_DAYS = 90
JOURNAL_TIMEOUT_SECONDS = 120
SECURITY_PACKAGES = ('openssh-server', 'openssh-client', 'openssh-sftp-server', 'tailscale')


def summarize_ssh_journal(lines):
    counts = dict.fromkeys(SSH_EVENTS, 0)
    first = last = None
    for line in lines:
        record = json.loads(line)
        timestamp = int(record['__REALTIME_TIMESTAMP']) // 1000000
        first = timestamp if first is None else min(first, timestamp)
        last = timestamp if last is None else max(last, timestamp)
        message = record.get('MESSAGE')
        if isinstance(message, str):
            for event, pattern in SSH_EVENTS.items():
                counts[event] += bool(pattern.search(message))
    return {
        'first_ssh_event_utc': first,
        'last_ssh_event_utc': last,
        'ssh_events': counts,
    }


def exposure(lines):
    records = sorted(set(lines))
    return {
        'count': len(records),
        'fingerprint': hashlib.sha256('\n'.join(records).encode()).hexdigest(),
    }


def command_output(*command, timeout=15):
    return subprocess.run(command, capture_output=True, text=True, check=True, timeout=timeout).stdout


def package_status():
    packages = {name: {'installed': None, 'candidate': None} for name in SECURITY_PACKAGES}
    try:
        policy = subprocess.run(
            ('apt-cache', 'policy', *SECURITY_PACKAGES), capture_output=True, text=True,
            check=True, timeout=15, env={**os.environ, 'LC_ALL': 'C'},
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return {'packages': packages, 'apt_policy_available': False}

    entry = None
    for line in policy.splitlines():
        if not line.startswith(' '):
            entry = packages.get(line.removesuffix(':'))
        elif entry is not None:
            match = re.fullmatch(r'\s+(Installed|Candidate):\s+(\S+)', line)
            if match:
                field, version = match.groups()
                entry[field.lower()] = version if version != '(none)' else None
    return {'packages': packages, 'apt_policy_available': True}


def collect(days):
    journal = command_output(
        'journalctl', '--since', f'{days} days ago', '--no-pager', '--quiet',
        '-o', 'json', '--output-fields=MESSAGE', '-t', 'sshd', '-t', 'sshd-session', '-t', 'sshd-auth',
        timeout=JOURNAL_TIMEOUT_SECONDS,
    )
    ssh = summarize_ssh_journal(journal.splitlines())
    jail = subprocess.run(['fail2ban-client', 'status', 'sshd'], capture_output=True, timeout=10)
    listeners = command_output('ss', '-H', '-lntu')
    published = command_output('docker', 'ps', '--format', '{{.Ports}}')
    return {
        'days': days,
        **ssh,
        'fail2ban_sshd_active': jail.returncode == 0,
        'package_security': package_status(),
        'reboot_required': Path('/run/reboot-required').exists(),
        'listeners': exposure(f'{fields[0]} {fields[4]}' for line in listeners.splitlines()
                              if len(fields := line.split()) >= 5),
        'docker_publishes': exposure(port.strip() for line in published.splitlines()
                                     for port in line.split(',') if '->' in port),
    }


def collect_hosts(root, hosts, days):
    report = {}
    for host in hosts:
        try:
            result = subprocess.run(
                [root / 'ansible/scripts/ssh-vps.sh', '--host', host, f'sudo -n python3 - --remote --days {days}'],
                input=Path(__file__).read_text(), capture_output=True, text=True, check=True,
                timeout=210, env={**os.environ, 'VPS_SSH_ROUTE': 'private'},
            )
            report[host] = json.loads(result.stdout)
        except (subprocess.SubprocessError, json.JSONDecodeError):
            report[host] = {'error': 'private SSH or remote collection failed'}
    return report


def save_report(directory, name, report):
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    with NamedTemporaryFile(mode='w', dir=directory, delete=False) as temporary:
        temporary_path = Path(temporary.name)
        try:
            json.dump(report, temporary, indent=2, sort_keys=True)
            temporary.write('\n')
            temporary.flush()
            temporary_path.replace(directory / name)
        finally:
            temporary_path.unlink(missing_ok=True)


def install_macos_weekly(root):
    if sys.platform != 'darwin':
        raise SystemExit('The weekly LaunchAgent is supported on macOS only.')
    path = Path.home() / 'Library/LaunchAgents/com.praefectusai.security-audit.plist'
    paths = [Path.home() / '.local/bin', Path('/opt/homebrew/bin'), Path('/usr/local/bin'), Path('/usr/bin'), Path('/bin')]
    config = plistlib.dumps({
        'Label': 'com.praefectusai.security-audit',
        'ProgramArguments': [sys.executable, str(Path(__file__).resolve()), '--save'],
        'WorkingDirectory': str(root),
        'StartCalendarInterval': {'Weekday': 1, 'Hour': 10, 'Minute': 0},
        'EnvironmentVariables': {'PATH': os.pathsep.join(map(str, paths))},
        'Umask': 0o077,
    })
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open('xb') as output:
            os.fchmod(output.fileno(), 0o600)
            output.write(config)
    except FileExistsError:
        if path.read_bytes() != config:
            raise SystemExit(f'Existing LaunchAgent differs: {path}')
    print(path)


def flag_exposure_drift(directory, hosts, before=None):
    previous_files = sorted(directory.glob('*.json'))
    if before is not None:
        previous_files = [path for path in previous_files
                          if re.fullmatch(r'\d{4}-\d{2}-\d{2}', path.stem) and path.name < before]
    if not previous_files:
        return
    previous = json.loads(previous_files[-1].read_text())['hosts']
    for name, current in hosts.items():
        baseline = previous.get(name, {})
        current['exposure_drift'] = {
            field: current[field] != baseline[field]
            for field in ('listeners', 'docker_publishes') if field in current and field in baseline
        }


def archive_report(directory, now, days):
    hosts = {'local': collect(days)}
    name = f'{now:%Y-%m-%d}.json'
    flag_exposure_drift(directory, hosts, before=name)
    report = {'collected_at_utc': now.isoformat(), 'hosts': hosts}
    save_report(directory, name, report)
    cutoff = (now.date() - timedelta(days=ARCHIVE_RETENTION_DAYS - 1)).isoformat()
    for path in directory.glob('*.json'):
        if re.fullmatch(r'\d{4}-\d{2}-\d{2}', path.stem) and path.stem < cutoff:
            path.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--days', type=int, choices=range(1, 32), default=7, metavar='1–31')
    parser.add_argument('--host', choices=HOSTS, action='append')
    parser.add_argument('--save', action='store_true')
    parser.add_argument('--archive', action='store_true', help='Save the local host report in the server archive.')
    parser.add_argument('--install-macos-weekly', action='store_true',
                        help='Install a LaunchAgent for Mondays at 10:00 local time, starting after login.')
    parser.add_argument('--remote', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    now = datetime.now(timezone.utc)
    if args.archive:
        archive_report(SERVER_ARCHIVE, now, args.days)
        return 0
    if args.remote:
        print(json.dumps(collect(args.days)))
        return 0

    root = Path(__file__).resolve().parents[3]
    if args.install_macos_weekly:
        install_macos_weekly(root)
        return 0
    hosts = collect_hosts(root, args.host or HOSTS, args.days)
    report = {'collected_at_utc': now.isoformat(), 'hosts': hosts}
    if args.save:
        directory = root / 'reports/private/security-audit'
        flag_exposure_drift(directory, hosts)
        save_report(directory, now.strftime('%Y%m%dT%H%M%S%fZ.json'), report)
    print(json.dumps(report, indent=2, sort_keys=True))
    return int(any('error' in host for host in hosts.values()))


if __name__ == '__main__':
    sys.exit(main())
