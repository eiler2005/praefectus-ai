# Monitoring and SSH regression tests

Run with the Python environment that provides Ansible (Jinja2 and PyYAML):

```bash
python -m unittest discover -s tests -v
```

The monitoring tests render the production monitor template with test data and cover
fleet inventory, healthchecks, missing services, failed inspection, restart
baselines across maintenance/reboots/recreation, restart severity and the
systemd journal source. They run without SSH, Docker or Telegram delivery.

The SSH tests use an isolated Vault fixture and a stub SSH executable. They
exercise the shell helper and the production Ansible inventory, including
legacy route selection, strict host-key checking on the private route and failure
when the private address is missing. CI runs these tests with Ansible installed.
The policy tests exercise the health gate's SSH checks with fixture settings
and verify detection of root authentication, Shields Up and Fail2ban drift.

Deployment validation is separate: review `20-monitoring.yml --check --diff`,
apply with operator approval, run the monitor twice, inspect timer/service
results and run `./verify.sh`. A WARN returns 1 and a CRIT returns 2; examine
the issue rather than equating every systemd failure with a script crash.
