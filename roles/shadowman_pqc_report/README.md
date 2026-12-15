<!-- This was created with Claude Code -->

shadowman_pqc_report
=====================

Renders the fleet-wide HTML PQC (post-quantum cryptography) posture reports
from the `pqc_crypto_report` fact set by `pqc.ansible.crypto_posture_snapshot`
(RHEL) and `pqc.ansible.crypto_posture_snapshot_windows` on each scanned host.
Produces a separate aggregate report per platform, and skips either one when
no hosts of that platform were scanned in the play.

It also writes a fleet-wide JSON report (CFF-style findings plus a per-host
compliance summary) built from the `pqc_normalized` fact set by
`pqc.ansible.normalize_pqc`, for dashboarding in tools like Grafana. See
"Grafana dashboard" below.

Requirements
------------

- Ansible 2.9 or higher
- Run after a play (or earlier in the same play) that has already set
  `pqc_crypto_report` in hostvars for every host, via the `pqc.ansible`
  collection's scan roles
- For the JSON report, that same play must also have run
  `pqc.ansible.normalize_pqc` against `pqc_crypto_report` and registered the
  result as `pqc_normalized` in hostvars (skipped per host, and omitted from
  the JSON, if not present)
- `ansible_os_family` must be gathered (facts collected) for every scanned host

Role Variables
--------------

* **shadowman_pqc_report_dest_host**: Host the rendered reports are written to (`delegate_to`)
  - Default: `localhost`
* **shadowman_pqc_report_mode**: File mode applied to both rendered reports
  - Default: `"0644"`
* **shadowman_pqc_report_rhel_template_src**: Path to the RHEL aggregate report template
  - Default: `/usr/share/ansible/collections/ansible_collections/pqc/ansible/roles/crypto_posture_snapshot/templates/report_aggregate.html.j2`
* **shadowman_pqc_report_rhel_dest**: Destination path for the rendered RHEL report
  - Default: `/var/www/html/pqc_rhel_fleet_report.html`
* **shadowman_pqc_report_windows_dest**: Destination path for the rendered Windows report
  - Default: `/var/www/html/pqc_windows_fleet_report.html`
* **shadowman_pqc_report_json_dest**: Destination path for the fleet-wide JSON report
  - Default: `/var/www/html/pqc_fleet_report.json`

The Windows report template (`report_aggregate_windows.html.j2`) is bundled with
this role, since no equivalent template ships in the `pqc.ansible` collection.

Dependencies
------------

None

Example Playbook
----------------

```yaml
- hosts: all
  roles:
    - role: pqc.ansible.crypto_posture_snapshot
      when: ansible_os_family == "RedHat"
    - role: pqc.ansible.crypto_posture_snapshot_windows
      when: ansible_os_family == "Windows"

  tasks:
    - name: Normalize PQC posture into CFF findings
      pqc.ansible.normalize_pqc:
        crypto_report: "{{ pqc_crypto_report }}"
      register: pqc_normalized
      when: pqc_crypto_report is defined

- hosts: all
  run_once: true
  roles:
    - role: shadowman_pqc_report
      vars:
        shadowman_pqc_report_dest_host: report.shadowman.dev
```

Grafana dashboard
-----------------

The JSON report is written next to the HTML reports (same `delegate_to` host,
same web root by default), so it's reachable over HTTP wherever the HTML
reports already are, e.g.:

```
http://report.shadowman.dev/pqc_fleet_report.json
```

It has the shape:

```json
{
  "generated_at": "2026-12-15T00:00:00Z",
  "summaries": [
    {"host": "web01.example.com", "platform": "rhel", "collected_at": "...",
     "total": 16, "pass": 11, "fail": 5, "error": 0,
     "not_applicable": 0, "not_checked": 0, "compliance_score": 68.8}
  ],
  "findings": [
    {"host": "web01.example.com", "rule_id": "pqc_openssl_mlkem_support",
     "title": "OpenSSL ML-KEM Key Exchange Support", "status": "fail",
     "severity": "high", "category": "Cryptographic Libraries", "...": "..."}
  ]
}
```

To chart it in Grafana (e.g. `grafprom.shadowman.dev`), install the
**Infinity** datasource plugin (`yesoreyeram-infinity-datasource`), point it
at the URL above, and query:

- `$.summaries[*]` — fleet-wide compliance score, pass/fail counts per host
- `$.findings[*]` — a findings table, filterable by `severity`/`category`/`status`

A starter dashboard is provided at `../../grafana/pqc-posture.json`
(repo path: `Ansible-Config/grafana/pqc-posture.json`). It has stat panels
for fleet readiness, high-severity failures, hosts scanned, and PQ-ready host
count, a per-host compliance bar chart, a per-host summary table, and a
failed-findings table. To use it:

1. Install the Infinity plugin in Grafana and add an Infinity datasource.
2. In Grafana, **Dashboards → New → Import**, upload `pqc-posture.json`.
3. When prompted, map the `PQC-Infinity` input to your Infinity datasource.
4. Set the `pqc_report_url` dashboard variable to your report URL if it
   differs from the default (`http://report.shadowman.dev/pqc_fleet_report.json`).

Each run overwrites the file, so panels reflect the latest scan only; there's
no history across runs unless the file is archived with a timestamp between
runs.

License
-------

GNU General Public License v3.0 or later

Author Information
------------------

Red Hat Ansible Automation Platform
