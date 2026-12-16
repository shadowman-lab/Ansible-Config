#!/usr/bin/python
# -*- coding: utf-8 -*-

# GNU General Public License v3.0+

DOCUMENTATION = r'''
---
module: generate_cbom_windows
short_description: Generate a CycloneDX v1.6 Cryptography Bill of Materials (CBOM) for Windows
description:
  - Companion to C(pqc.ansible.generate_cbom) for the Windows-shaped C(pqc_crypto_report)
    produced by C(pqc.ansible.crypto_posture_snapshot_windows). That module only understands
    the RHEL-shaped report (C(system_certificates), C(ssh_host_keys), C(openssl_version), ...),
    so Windows hosts were always reported with zero CBOM components.
  - Transforms Windows certificate-store entries, Schannel TLS supported groups, and OpenSSH for
    Windows key-exchange algorithms into CycloneDX v1.6 components with cryptoProperties
    (algorithms, certificates, protocols).
  - Builds the same dependency-graph shape as C(pqc.ansible.generate_cbom) (host -> certificate ->
    algorithm/key, host -> protocol -> algorithm), so output from both modules can be combined in
    the same fleet-wide report.
  - Output conforms to the CycloneDX v1.6 CBOM JSON schema (ECMA-424).
  - Read-only evaluation — does not modify any system state.
  - Bundled with the C(shadowman_pqc_cbom_windows) role's C(library/) directory rather than a
    collection, so it is available by its short name to any play that uses the role.
options:
  crypto_report:
    description: >
      The C(pqc_crypto_report) fact dictionary from C(pqc.ansible.crypto_posture_snapshot_windows)
      (a dict with C(platform) set to C(windows) and the C(windows_*) keys).
    type: dict
    required: true
  output_file:
    description: >
      Optional path to write the CBOM JSON output.
      If omitted, the CBOM is returned only in the module result.
    type: str
    required: false
author:
  - Alexander Dworjan (@adworjan)
'''

EXAMPLES = r'''
- name: Generate CBOM from Windows crypto posture
  generate_cbom_windows:
    crypto_report: "{{ pqc_crypto_report }}"
  register: pqc_cbom
  when: pqc_crypto_report is defined and ansible_os_family == "Windows"
  delegate_to: localhost
  become: false

- name: Show CBOM component count
  ansible.builtin.debug:
    msg: "CBOM contains {{ pqc_cbom.cbom.components | length }} cryptographic components"

- name: Write CBOM to file
  generate_cbom_windows:
    crypto_report: "{{ pqc_crypto_report }}"
    output_file: /tmp/cbom-{{ inventory_hostname }}.json
'''

RETURN = r'''
cbom:
  description: Complete CycloneDX v1.6 CBOM document
  returned: always
  type: dict
output_file:
  description: Path to the written output file (if requested)
  returned: when output_file is specified
  type: str
'''

import hashlib
import json
import os
import re
import uuid

from ansible.module_utils.basic import AnsibleModule

# Friendly-name vocabulary used by .NET / PowerShell (SignatureAlgorithm.FriendlyName,
# PublicKey.Oid.FriendlyName) and by ssh -Q kex / Get-TlsEccCurve. This is a different
# vocabulary from the OpenSSL OID names pqc.ansible.generate_cbom classifies, so it is
# matched separately rather than reusing that module's table.
ALGORITHM_OID_MAP = {
    'rsa': '1.2.840.113549.1.1.1',
    'sha1rsa': '1.2.840.113549.1.1.5',
    'sha256rsa': '1.2.840.113549.1.1.11',
    'sha384rsa': '1.2.840.113549.1.1.12',
    'sha512rsa': '1.2.840.113549.1.1.13',
    'md5rsa': '1.2.840.113549.1.1.4',
    'ecc': '1.2.840.10045.2.1',
    'sha256ecdsa': '1.2.840.10045.4.3.2',
    'sha384ecdsa': '1.2.840.10045.4.3.3',
    'sha512ecdsa': '1.2.840.10045.4.3.4',
    'dsa': '1.2.840.10040.4.1',
    'curve25519': '1.3.101.110',
    'nistp256': '1.2.840.10045.3.1.7',
    'nistp384': '1.3.132.0.34',
    'nistp521': '1.3.132.0.35',
    'ml-kem-768': '2.16.840.1.101.3.4.4.2',
    'ml-kem-1024': '2.16.840.1.101.3.4.4.3',
    'ml-dsa-65': '2.16.840.1.101.3.4.3.18',
    'ml-dsa-87': '2.16.840.1.101.3.4.3.19',
}

# Mirrors the NIST security categories used by pqc.ansible.generate_cbom, kept in sync by
# hand since this role and that collection are versioned independently.
NIST_PQC_SECURITY_LEVELS = {
    'ml-kem-512': 1, 'mlkem512': 1,
    'ml-kem-768': 3, 'mlkem768': 3,
    'ml-kem-1024': 5, 'mlkem1024': 5,
    'ml-dsa-44': 2, 'ml-dsa-65': 3, 'ml-dsa-87': 5,
    'slh-dsa': 1, 'sphincs': 1,
    'falcon-512': 1, 'falcon-1024': 5,
    'kyber512': 1, 'kyber768': 3, 'kyber1024': 5,
    'dilithium2': 2, 'dilithium3': 3, 'dilithium5': 5,
}

CLASSICAL_SECURITY_LEVELS = {
    'rsa-1024': 80, 'rsa-2048': 112, 'rsa-3072': 128, 'rsa-4096': 152,
    'ecc-256': 128, 'ecc-384': 192, 'ecc-521': 256,
    'curve25519': 128,
    'nistp256': 128, 'nistp384': 192, 'nistp521': 256,
    'dsa-1024': 80, 'dsa-2048': 112, 'dsa-3072': 128,
    'sha1rsa': 80, 'sha256rsa': 128, 'sha384rsa': 192, 'sha512rsa': 256,
    'sha256ecdsa': 128, 'sha384ecdsa': 192, 'sha512ecdsa': 256,
}

_PQC_ALGORITHM = re.compile(
    r'(?i)ml-?kem|ml-?dsa|kyber|dilithium|sphincs|slh-?dsa|falcon'
)


def _algorithm_is_pqc(name):
    """Return True when an algorithm/group/KEX name is a PQC algorithm."""
    return bool(name) and _PQC_ALGORITHM.search(name) is not None


def _stable_ref(prefix, value):
    """Generate a deterministic bom-ref from a prefix and value."""
    digest = hashlib.sha256(f'{prefix}:{value}'.encode()).hexdigest()[:12]
    return f'{prefix}-{digest}'


def _lookup_oid(algo_name):
    return ALGORITHM_OID_MAP.get(algo_name.lower(), '')


def _nist_quantum_level(algo_name):
    lower = algo_name.lower()
    for pattern, level in NIST_PQC_SECURITY_LEVELS.items():
        if pattern in lower:
            return level
    return 0


def _classical_security_level(algo_name, key_size=0):
    lower = algo_name.lower()
    if key_size:
        composite = f'{lower}-{key_size}'
        if composite in CLASSICAL_SECURITY_LEVELS:
            return CLASSICAL_SECURITY_LEVELS[composite]
    for pattern, level in CLASSICAL_SECURITY_LEVELS.items():
        if pattern in lower:
            return level
    return 0


def _classify_primitive(algo_name):
    """Map a Windows/.NET algorithm friendly name to its CycloneDX cryptoPrimitive."""
    lower = algo_name.lower()
    if any(k in lower for k in ('ml-kem', 'mlkem', 'kyber')):
        return 'kem'
    if any(s in lower for s in ('rsa', 'ecdsa')) and 'sha' in lower:
        return 'signature'
    if any(k in lower for k in ('ml-dsa', 'mldsa', 'dilithium', 'sphincs', 'slh-dsa', 'falcon', 'dsa')):
        return 'signature'
    if any(h in lower for h in ('sha1', 'sha256', 'sha384', 'sha512', 'md5')):
        return 'hash'
    if any(k in lower for k in ('rsa', 'ecc', 'dsa')):
        return 'pke'
    if any(k in lower for k in ('curve25519', 'nistp256', 'nistp384', 'nistp521', 'ecdh')):
        return 'key-agree'
    return 'unknown'


def _parse_algo_size(algo_name, key_size=0):
    """Best-effort parameter set identifier from algorithm name or key_size."""
    if key_size:
        return str(key_size)
    match = re.search(r'(\d+)', algo_name)
    if match:
        return match.group(1)
    return ''


class CbomBuilder:
    """Accumulates CycloneDX v1.6 components and dependencies for a Windows host."""

    def __init__(self, host, collected_at):
        self._host = host
        self._collected_at = collected_at
        self._components = []
        self._dependencies = {}
        self._algo_cache = {}
        self._host_ref = _stable_ref('host', host)

    def _add_dependency(self, parent_ref, child_ref):
        self._dependencies.setdefault(parent_ref, set()).add(child_ref)

    def _tag_service(self, ref, service):
        if not service:
            return
        for comp in self._components:
            if comp.get('bom-ref') != ref:
                continue
            props = comp.setdefault('properties', [])
            if any(isinstance(prop, dict) and prop.get('name') == 'pqc:service' for prop in props):
                return
            props.append({'name': 'pqc:service', 'value': service})
            return

    def _get_or_create_algorithm(self, algo_name, key_size=0):
        """Return bom-ref for an algorithm, creating the component if new."""
        cache_key = (algo_name.lower(), key_size)
        if cache_key in self._algo_cache:
            return self._algo_cache[cache_key]

        ref = _stable_ref('algo', f'{algo_name.lower()}:{key_size}')
        primitive = _classify_primitive(algo_name)
        param_set = _parse_algo_size(algo_name, key_size)
        oid = _lookup_oid(algo_name)
        nist_ql = _nist_quantum_level(algo_name)
        classical_sl = _classical_security_level(algo_name, key_size)

        algo_props = {'primitive': primitive}
        if param_set:
            algo_props['parameterSetIdentifier'] = param_set
        if classical_sl:
            algo_props['classicalSecurityLevel'] = classical_sl
        algo_props['nistQuantumSecurityLevel'] = nist_ql

        crypto_functions = []
        if primitive == 'signature':
            crypto_functions = ['sign', 'verify']
        elif primitive == 'pke':
            crypto_functions = ['encrypt', 'decrypt']
        elif primitive == 'hash':
            crypto_functions = ['digest']
        elif primitive in ('kem', 'key-agree'):
            crypto_functions = ['encapsulate', 'decapsulate']
        if crypto_functions:
            algo_props['cryptoFunctions'] = crypto_functions

        component = {
            'type': 'cryptographic-asset',
            'bom-ref': ref,
            'name': algo_name,
            'cryptoProperties': {
                'assetType': 'algorithm',
                'algorithmProperties': algo_props,
            },
        }
        if _algorithm_is_pqc(algo_name):
            component['properties'] = [{'name': 'pqc:algorithm-class', 'value': 'pqc'}]
        if oid:
            component['cryptoProperties']['oid'] = oid

        self._components.append(component)
        self._algo_cache[cache_key] = ref
        return ref

    def add_certificate(self, cert_data):
        """Add a Windows certificate-store entry and its linked algorithm + key material."""
        cert_path = cert_data.get('path', 'unknown')
        sig_algo = cert_data.get('signature_algorithm', 'unknown')
        pub_algo = cert_data.get('public_key_algorithm', 'unknown')
        pub_size = int(cert_data.get('public_key_size', 0) or 0)

        subject = cert_data.get('subject', 'unknown')
        issuer = cert_data.get('issuer', 'unknown')
        not_after = cert_data.get('expires', '')

        sig_algo_ref = self._get_or_create_algorithm(sig_algo)

        key_algo_ref = self._get_or_create_algorithm(pub_algo, pub_size)
        key_ref = _stable_ref('key', f'{cert_path}:{pub_algo}:{pub_size}')
        key_component = {
            'type': 'cryptographic-asset',
            'bom-ref': key_ref,
            'name': f'{pub_algo} {pub_size}-bit' if pub_size else pub_algo,
            'cryptoProperties': {
                'assetType': 'related-crypto-material',
                'relatedCryptoMaterialProperties': {
                    'type': 'public-key',
                    'algorithmRef': key_algo_ref,
                    'state': 'active',
                },
            },
        }
        if pub_size:
            key_component['cryptoProperties']['relatedCryptoMaterialProperties']['size'] = pub_size
        self._components.append(key_component)
        self._add_dependency(key_ref, key_algo_ref)

        cert_ref = _stable_ref('wincert', cert_path)
        cert_name = os.path.basename(cert_path) if cert_path != 'unknown' else str(subject)
        cert_props = {
            'subjectName': str(subject),
            'issuerName': str(issuer),
            'signatureAlgorithmRef': sig_algo_ref,
            'subjectPublicKeyRef': key_ref,
            'certificateFormat': 'X.509',
        }
        if not_after:
            cert_props['notValidAfter'] = str(not_after)

        cert_component = {
            'type': 'cryptographic-asset',
            'bom-ref': cert_ref,
            'name': cert_name,
            'cryptoProperties': {
                'assetType': 'certificate',
                'certificateProperties': cert_props,
            },
        }
        self._components.append(cert_component)
        self._add_dependency(cert_ref, sig_algo_ref)
        self._add_dependency(cert_ref, key_ref)
        self._add_dependency(self._host_ref, cert_ref)

    def add_schannel_library(self, tls_groups):
        """Add Schannel as a library component with its enabled TLS supported groups."""
        if isinstance(tls_groups, str):
            tls_groups = [tls_groups]
        names = [str(g).strip() for g in (tls_groups or []) if str(g).strip()]

        lib_ref = _stable_ref('lib', 'schannel')
        self._components.append({
            'type': 'library',
            'bom-ref': lib_ref,
            'name': 'Schannel',
        })
        self._add_dependency(self._host_ref, lib_ref)

        for name in names:
            ref = self._get_or_create_algorithm(name)
            self._add_dependency(lib_ref, ref)

    def add_openssh_protocol(self, openssh_data):
        """Add OpenSSH for Windows as an SSH protocol component with its KEX algorithms."""
        openssh_data = openssh_data or {}
        installed = openssh_data.get('installed')
        if isinstance(installed, str):
            installed = installed.strip().lower() in ('true', 'yes', '1')
        if not installed:
            return

        algorithms = openssh_data.get('kex_algorithms') or []
        if isinstance(algorithms, str):
            algorithms = [algorithms]
        names = [str(a).strip() for a in algorithms if str(a).strip()]

        proto_ref = _stable_ref('ssh', f'{self._host}:22')
        algo_refs = [self._get_or_create_algorithm(name) for name in names]

        proto_component = {
            'type': 'cryptographic-asset',
            'bom-ref': proto_ref,
            'name': 'OpenSSH for Windows (sshd)',
            'cryptoProperties': {
                'assetType': 'protocol',
                'protocolProperties': {
                    'type': 'ssh',
                    'cryptoRefArray': list(dict.fromkeys(algo_refs)),
                },
            },
            'properties': [{
                'name': 'pqc:algorithms',
                'value': ','.join(names),
            }],
        }
        self._components.append(proto_component)
        self._tag_service(proto_ref, 'ssh')
        for ref in algo_refs:
            self._add_dependency(proto_ref, ref)
            self._tag_service(ref, 'ssh')
        self._add_dependency(self._host_ref, proto_ref)

    def build(self):
        """Assemble the final CycloneDX v1.6 BOM document."""
        metadata = {
            'timestamp': self._collected_at,
            'lifecycles': [{'phase': 'operations'}],
            'component': {
                'type': 'device',
                'bom-ref': self._host_ref,
                'name': self._host,
            },
            'tools': {
                'components': [
                    {
                        'type': 'application',
                        'name': 'shadowman_pqc_cbom_windows',
                        'version': '1.0.0',
                    },
                ],
            },
        }

        bom = {
            'bomFormat': 'CycloneDX',
            'specVersion': '1.6',
            'serialNumber': f'urn:uuid:{uuid.uuid4()}',
            'version': 1,
            'metadata': metadata,
            'components': self._components,
            'dependencies': self._build_dependencies(),
            'properties': [
                {'name': 'pqc:scanner:tier', 'value': '1'},
                {'name': 'pqc:platform', 'value': 'windows'},
            ],
        }
        return bom

    def _build_dependencies(self):
        deps = []
        all_refs = {self._host_ref}
        for comp in self._components:
            all_refs.add(comp['bom-ref'])

        for ref in all_refs:
            children = self._dependencies.get(ref, set())
            deps.append({'ref': ref, 'dependsOn': sorted(children)})
        return deps


def transform_report(report):
    """Transform a Windows-shaped pqc_crypto_report into a CycloneDX v1.6 CBOM."""
    host = report.get('host', 'unknown')
    collected_at = report.get('collected_at', '')

    builder = CbomBuilder(host, collected_at)

    for cert in report.get('windows_certificates', []):
        builder.add_certificate(cert)

    builder.add_schannel_library(report.get('windows_tls_groups'))
    builder.add_openssh_protocol(report.get('windows_openssh'))

    bom = builder.build()

    bom['properties'].append({
        'name': 'windows:os-name',
        'value': str(report.get('windows_os_name', '')),
    })
    bom['properties'].append({
        'name': 'windows:os-version',
        'value': str(report.get('windows_os_version', '')),
    })
    bom['properties'].append({
        'name': 'windows:os-build',
        'value': str(report.get('windows_os_build', '')),
    })
    bom['properties'].append({
        'name': 'windows:os-display-version',
        'value': str(report.get('windows_os_display_version', '')),
    })

    return bom


def main():
    module = AnsibleModule(
        argument_spec=dict(
            crypto_report=dict(type='dict', required=True),
            output_file=dict(type='str', required=False, default=None),
        ),
        supports_check_mode=True,
    )

    report = module.params['crypto_report']
    output_file = module.params['output_file']

    if str(report.get('platform', '')).strip().lower() != 'windows':
        module.warn(
            "crypto_report.platform is not 'windows' — generate_cbom_windows only reads "
            "the windows_* keys, so the CBOM may be empty for a RHEL-shaped report."
        )

    cbom = transform_report(report)

    if output_file and not module.check_mode:
        output_dir = os.path.dirname(output_file)
        if output_dir and not os.path.exists(output_dir):
            os.makedirs(output_dir)
        with open(output_file, 'w') as f:
            json.dump(cbom, f, indent=2)

    module.exit_json(
        changed=False,
        cbom=cbom,
        output_file=output_file or '',
    )


if __name__ == '__main__':
    main()
