<!-- This was created with Claude Code -->

shadowman_pqc_report
=====================

Renders the fleet-wide HTML PQC (post-quantum cryptography) posture reports
from the `pqc_crypto_report` fact set by `pqc.ansible.crypto_posture_snapshot`
(RHEL) and `pqc.ansible.crypto_posture_snapshot_windows` on each scanned host.
Produces a separate aggregate report per platform, and skips either one when
no hosts of that platform were scanned in the play.

It also writes a fleet-wide JSON report built from facts computed on each
host after the scan roles run — CFF-style findings and a per-host compliance
summary (`pqc_normalized`), a Host-Overview-style row per host (`pqc_overview`),
and itemized SSH key/certificate/TLS-service detail (`pqc_detail`) — for
dashboarding in tools like Grafana. See "Grafana dashboard" below.

Requirements
------------

- Ansible 2.9 or higher
- Run after a play (or earlier in the same play) that has already set
  `pqc_crypto_report` in hostvars for every host, via the `pqc.ansible`
  collection's scan roles
- For the JSON report, that same play must also have computed the following
  per host and registered them in hostvars (each is skipped, and simply
  omitted from the JSON, for any host where it's missing):
  - `pqc_normalized` — result of `pqc.ansible.normalize_pqc` against
    `pqc_crypto_report` (run with `delegate_to: localhost`, since it's a
    Python-only module that can't execute against Windows/WinRM targets)
  - `pqc_cbom` — result of `pqc.ansible.generate_cbom` (RHEL hosts) or the
    `shadowman_pqc_cbom_windows` role (Windows hosts, which bundles its own
    `generate_cbom_windows` module since `pqc.ansible.generate_cbom` only
    understands the RHEL-shaped report) against `pqc_crypto_report`,
    registered to the same `pqc_cbom` variable name so either source flows
    into `pqc_overview.cbom_components` below (also needs
    `delegate_to: localhost`, since both are Python-only modules)
  - `pqc_overview` — a hand-built dict mirroring the HTML report's Host
    Overview row (OS/OpenSSL version, crypto-policy or build, PQC-ready flag,
    SSH key/cert/TLS-service vulnerable-vs-total counts, OpenSSH status,
    CBOM component count)
  - `pqc_detail` — a dict of `ssh_host_keys`/`certificates`/`tls_services`
    lists, each item tagged with `host`, for per-host drill-down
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

See `Ansible-Config/pqcreport.yml` for the full working example (scan roles,
`normalize_pqc`, `generate_cbom`, and the `pqc_overview`/`pqc_detail`
set_fact tasks) followed by:

```yaml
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
     "not_applicable": 0, "not_checked": 0, "compliance_score": 68.8,
     "os_info": "OpenSSL 3.2.2", "policy_or_build": "FUTURE",
     "pqc_ready": true,
     "ssh_keys_total": 3, "ssh_keys_vulnerable": 1,
     "certs_total": 12, "certs_vulnerable": 4,
     "tls_services_total": 2, "tls_services_vulnerable": 0,
     "openssh_installed": false, "openssh_pqc": false,
     "cbom_components": 27}
  ],
  "findings": [
    {"host": "web01.example.com", "rule_id": "pqc_openssl_mlkem_support",
     "title": "OpenSSL ML-KEM Key Exchange Support", "status": "fail",
     "severity": "high", "category": "Cryptographic Libraries", "...": "..."}
  ],
  "ssh_host_keys": [
    {"host": "web01.example.com", "path": "/etc/ssh/ssh_host_ed25519_key",
     "algorithm": "ed25519", "bits": 256, "risk": "quantum_vulnerable"}
  ],
  "certificates": [
    {"host": "web01.example.com", "path": "/etc/pki/tls/certs/server.pem",
     "public_key_algorithm": "rsaEncryption", "public_key_size": 2048,
     "expires": "2027-01-01", "risk": "quantum_vulnerable"}
  ],
  "tls_services": [
    {"host": "web01.example.com", "port": 443, "protocol": "TLSv1.3",
     "cipher": "TLS_AES_256_GCM_SHA384", "key_exchange": "x25519",
     "key_exchange_risk": "quantum_vulnerable"}
  ]
}
```

`os_info`/`policy_or_build`/`openssh_installed`/`openssh_pqc` are RHEL- or
Windows-specific (the other platform's row just carries the not-applicable
default — `""`/`0`/`false`); `certificates` mixes RHEL (`path`) and Windows
(`subject`) rows in one array, distinguished by whichever field is populated.
`cbom_components` is populated for both platforms — RHEL hosts via
`pqc.ansible.generate_cbom`, Windows hosts via
`shadowman.reports.generate_cbom_windows` (see `Ansible-Config/pqcreport.yml`).

To chart it in Grafana (e.g. `grafprom.shadowman.dev`), install the
**Infinity** datasource plugin (`yesoreyeram-infinity-datasource`), point it
at the URL above, and query whichever top-level array a panel needs via
`root_selector` (`summaries`, `findings`, `ssh_host_keys`, `certificates`,
`tls_services`).

The Infinity datasource's query-level `filters` array proved unreliable
against the installed plugin version while building these dashboards — wrong
operator names (`==` instead of `equals` for strings, `>=` not recognized at
all for numbers), ANDing multiple filters together, and substituting a
dashboard variable (`${pqc_host}`) into a filter's `value` all failed
silently rather than erroring, so a broken filter just returns unfiltered
(or empty) data instead of failing visibly. Because of that, both dashboards
below now avoid `filters` where possible:

- Single-literal-value conditions (e.g. `status == fail`, `severity == high`,
  numeric thresholds) are applied with a Grafana-core **`filterByValue`
  transformation** on the panel instead, since that's datasource-independent.
- Per-host filtering also uses a `filterByValue` transformation, with the
  filter's value set to the `$pqc_host` dashboard variable (e.g. `fieldName:
  "Host"`, matcher `equal`, value `$pqc_host`). Unlike Infinity's own
  `filters` array, Grafana-core transformations do correctly substitute
  dashboard variables, so this reliably narrows every table to the host
  picked in the dropdown. Grafana's built-in column filter (the funnel icon
  in a table's column header) remains available as a 100% client-side manual
  fallback if needed.

Two starter dashboards are provided under `../../grafana/`
(repo path: `Ansible-Config/grafana/`):

- **`pqc-posture.json`** — fleet-wide view: stat tiles (fleet readiness,
  high-severity failures, hosts scanned, PQ-ready count), a per-host
  compliance bar chart, a full Host Overview table (mirrors the HTML
  report's table), and a failed-findings table.
- **`pqc-host-detail.json`** — companion per-host drill-down: SSH host keys,
  certificates, active TLS services, and failed findings. A `pqc_host`
  dropdown (a Grafana "Query" variable backed by the Infinity datasource,
  listing real hostnames from `summaries[*].host`) filters all four tables
  to the selected host via a `filterByValue` transformation on each panel.

To use either:

1. Install the Infinity plugin in Grafana and add an Infinity datasource.
2. In Grafana, **Dashboards → New → Import**, upload the dashboard JSON.
3. When prompted, map the `PQC-Infinity` input to your Infinity datasource.
4. Set the `pqc_report_url` dashboard variable to your report URL if it
   differs from the default (`http://report.shadowman.dev/pqc_fleet_report.json`).

These dashboards were hand-authored against the Infinity plugin's query
schema rather than exported from a running Grafana. Panel queries and
transformations are the more reliable part (core Grafana or simple literal
filters); the `pqc_host` variable's "Query" type config is the highest-risk
piece — variable-query editors are the most version-sensitive part of any
datasource plugin, and if the dropdown comes in empty or broken after
import, recreate it manually: Dashboard settings → Variables → New variable
→ type **Query**, datasource **Infinity**, then configure a JSON query with
`root_selector: summaries` and a `host` column, the same as any panel query.

Each run overwrites the file, so panels reflect the latest scan only; there's
no history across runs unless the file is archived with a timestamp between
runs.

License
-------

GNU General Public License v3.0 or later

Author Information
------------------

Red Hat Ansible Automation Platform
