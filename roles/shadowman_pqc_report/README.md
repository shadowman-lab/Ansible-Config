<!-- This was created with Claude Code -->

shadowman_pqc_report
=====================

Renders the fleet-wide HTML PQC (post-quantum cryptography) posture reports
from the `pqc_crypto_report` fact set by `pqc.ansible.crypto_posture_snapshot`
(RHEL) and `pqc.ansible.crypto_posture_snapshot_windows` on each scanned host.
Produces a separate aggregate report per platform, and skips either one when
no hosts of that platform were scanned in the play.

Requirements
------------

- Ansible 2.9 or higher
- Run after a play (or earlier in the same play) that has already set
  `pqc_crypto_report` in hostvars for every host, via the `pqc.ansible`
  collection's scan roles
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

- hosts: all
  run_once: true
  roles:
    - role: shadowman_pqc_report
      vars:
        shadowman_pqc_report_dest_host: report.shadowman.dev
```

License
-------

GNU General Public License v3.0 or later

Author Information
------------------

Red Hat Ansible Automation Platform
