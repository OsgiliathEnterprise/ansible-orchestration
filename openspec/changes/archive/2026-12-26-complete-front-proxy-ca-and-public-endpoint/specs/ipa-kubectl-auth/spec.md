# Spec Delta

## MODIFIED Requirements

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
