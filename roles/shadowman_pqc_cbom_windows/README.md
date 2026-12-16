<!-- This was created with Claude Code -->

shadowman_pqc_cbom_windows
===========================

Generates a CycloneDX v1.6 Cryptography Bill of Materials (CBOM) from the
Windows-shaped `pqc_crypto_report` fact set by
`pqc.ansible.crypto_posture_snapshot_windows`.

`pqc.ansible.generate_cbom` only understands the RHEL-shaped report
(`system_certificates`, `ssh_host_keys`, `openssl_version`, ...), so Windows
hosts were always reported with zero CBOM components. This role bundles a
companion module, `generate_cbom_windows`, under its own `library/` directory
so it's available by its short name to any play that uses the role — no
extra collection install is required.

The module transforms Windows certificate-store entries, Schannel TLS
supported groups, and OpenSSH for Windows key-exchange algorithms into
CycloneDX v1.6 components (certificates, algorithms, protocols, a library
component for Schannel), with the same dependency-graph shape
`pqc.ansible.generate_cbom` produces, so output from both can be combined in
the same fleet-wide report.

Requirements
------------

- Run after `pqc.ansible.crypto_posture_snapshot_windows` has set
  `pqc_crypto_report` in hostvars for the host (role only acts on hosts
  where `ansible_os_family == "Windows"`)

Role Variables
---------------

None. The role runs a single task that calls the bundled module and
registers its result to `pqc_cbom`, matching the variable name
`pqc.ansible.generate_cbom` registers on RHEL hosts.

Example Playbook
-----------------

```yaml
- hosts: all
  roles:
    - role: pqc.ansible.crypto_posture_snapshot_windows
      when: ansible_os_family == "Windows"
    - role: shadowman_pqc_cbom_windows
```

See `Ansible-Config/pqcreport.yml` for the full working example alongside
`pqc.ansible.generate_cbom` (RHEL) and the `shadowman_pqc_report` role that
renders the fleet-wide reports from both.

Dependencies
------------

None

License
-------

GNU General Public License v3.0 or later

Author Information
-------------------

Alexander Dworjan
