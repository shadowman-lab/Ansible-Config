<!-- This was created with Claude Code -->

shadowman_patching_hosts_lookup
================================

An Ansible role that pulls patching target hosts directly from an AAP inventory,
based on the value of `patching_group`.

- `Both` returns all `tag_Windows` and `tag_RHEL` hosts from the Shadowman Production
  inventory.
- `Windows` returns only `tag_Windows` hosts.
- `RHEL` returns only `tag_RHEL` hosts.

The resulting hostnames are returned as an array via `set_stats` under the
`patching_target_hosts` key.

Requirements
------------

- Ansible 2.9 or higher
- A controller credential injected into the job (`CONTROLLER_HOST` /
  `CONTROLLER_OAUTH_TOKEN` environment variables) so the
  `ansible.controller.controller_api` lookup plugin can authenticate to AAP.

Role Variables
--------------

* **patching_group**: Which set of hosts to pull. One of `Both`, `Windows`, `RHEL`.
  - Default: `Both`
* **shadowman_patching_hosts_lookup_inventory_name**: Name of the AAP inventory to query.
  - Default: `Shadowman Production`
* **shadowman_patching_hosts_lookup_windows_group**: Name of the inventory group containing
  Windows hosts.
  - Default: `tag_Windows`
* **shadowman_patching_hosts_lookup_rhel_group**: Name of the inventory group containing
  RHEL hosts.
  - Default: `tag_RHEL`

Dependencies
------------

None

Example Playbook
----------------

```yaml
- hosts: localhost
  gather_facts: false
  roles:
    - role: shadowman_patching_hosts_lookup
```

License
-------

GNU General Public License v3.0 or later

Author Information
------------------

Red Hat Ansible Automation Platform
