# IPA Kubectl Auth

## Purpose

Manage Kubernetes admin user authentication using IPA-signed certificates. The admin user certificate is generated via the FreeIPA PKI `kubernetes-ca` sub-CA, and the kubeconfig is configured to trust the IPA CA for client authentication.

## Requirements

### Requirement: Admin user certificate is IPA-signed
The system SHALL generate a private key and SAN-free CSR for the cluster administrator, request a certificate from `kubeclusteradm` (CA #2) via `ipacert` (`kubeAdministrators` profile), and install `/home/kubecreds/kubeadm.crt` as a two-certificate fullchain PEM (admin leaf followed by the `kubeclusteradm` CA certificate).

#### Scenario: Admin cert is IPA-signed
- **WHEN** the role runs and the admin certificate does not exist
- **THEN** a private key is generated at `/home/kubecreds/kubeadm.pem` and a SAN-free CSR is generated with CN matching `ipa_kube_admin_principal`
- **THEN** the certificate is requested via `ipacert` with `ca=kubeclusteradm`, `profile_id=kubeAdministrators`
- **THEN** `/home/kubecreds/kubeadm.crt` contains the issued leaf certificate followed by the `kubeclusteradm` CA certificate, chaining to `/etc/ipa/ca.crt`

#### Scenario: Single-leaf admin cert is upgraded to fullchain in-place
- **WHEN** the role runs on an existing master whose `/home/kubecreds/kubeadm.crt` holds only the single leaf certificate
- **THEN** the `kubeclusteradm` CA certificate is appended so `/home/kubecreds/kubeadm.crt` holds the two-certificate fullchain without regenerating the private key

#### Scenario: Admin cert already exists
- **WHEN** the role runs and `/home/kubecreds/kubeadm.crt` already exists as a two-certificate fullchain
- **THEN** no new certificate request or file rewrite is performed and the task reports no change

### Requirement: Kubeconfig trusts kubernetes-ca
The kubeconfig used for `kubectl` authentication SHALL reference the `kubernetes-ca` certificate as the certificate authority. Trust is achieved automatically because `admin.conf` references `/etc/kubernetes/pki/ca.crt` by path, which is replaced with the `kubernetes-ca` cert during the `ipa-pki-bootstrap` swap.

#### Scenario: Kubeconfig CA is set to kubernetes-ca
- **WHEN** the role runs
- **THEN** `/etc/kubernetes/pki/ca.crt` contains the `kubernetes-ca` certificate (from `ipa-pki-bootstrap`)
- **THEN** the kubeconfig at `/etc/kubernetes/admin.conf` references `/etc/kubernetes/pki/ca.crt` as `certificate-authority`
- **THEN** `kubectl` commands using this kubeconfig trust certificates signed by `kubernetes-ca`

### Requirement: Kubeconfig credentials reference IPA-signed cert
The kubeconfig SHALL reference the IPA-signed admin certificate and key for client authentication.

#### Scenario: Kubeconfig credentials are set
- **WHEN** the role runs
- **THEN** the kubeconfig contains `client-certificate` pointing to `/home/kubecreds/kubeadm.crt`
- **THEN** the kubeconfig contains `client-key` pointing to `/home/kubecreds/kubeadm.pem`

### Requirement: Cleanup task extracts serial numbers from certificate files
The `delete-ipa-cleanup.yml` task SHALL extract each certificate's serial number directly from its installed file (using openssl) before revoking it through the `freeipa.ansible_freeipa.ipacert` module.

#### Scenario: Serial extracted and used for revocation
- **WHEN** the cleanup task runs with `reset_kube: true` and a certificate file exists on disk
- **THEN** the serial number is extracted from the certificate using openssl
- **THEN** the certificate is revoked via `ipacert` module with both `serial_number` set to the extracted value and `state: revoked`

#### Scenario: Missing cert does not fail teardown
- **WHEN** the cleanup task runs and a certificate file has been removed or was never issued
- **THEN** revocation for that certificate is skipped without failing the play

### Requirement: IPA certificates are revoked on teardown
When the cluster is destroyed with `reset_kube: true`, the system SHALL revoke IPA-signed certificates using their serial numbers extracted from the installed certificate files, and clean up IPA DNS records and service principals.

#### Scenario: Certs are revoked on teardown
- **WHEN** the role runs with `reset_kube: true`
- **THEN** each IPA-signed certificate's serial number is extracted from its file on disk using openssl
- **THEN** certificates are revoked via `ipacert` module with `state: revoked` and `serial_number` set to the extracted value
- **THEN** IPA DNS records for `apiserver.kubernetes.<domain>` are removed
- **THEN** IPA service principals are cleaned up
