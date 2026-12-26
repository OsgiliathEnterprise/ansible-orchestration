# kube-drain-reset — Delta

## ADDED Requirements

### Requirement: Reset is scoped to Kubernetes state
When `reset_kube` is true, the reset path SHALL perform the Kubernetes drain, node deletion, `kubeadm reset`, and stale kubeconfig/PKI cleanup needed for a rebuild, while preserving containerd runtime state and IPA CA/ACL/certificate-profile state. Certificate revocation SHALL apply only to IPA-signed certificate material that the reset removes.

#### Scenario: Existing cluster is rebuilt without runtime or PKI deletion
- **WHEN** `reset_kube` is true on an initialized cluster
- **THEN** the Kubernetes drain, node deletion, and `kubeadm reset` still run
- **AND** containerd state and the IPA CA, CA ACL, and certificate profiles remain present

#### Scenario: Discarded certificates are revoked without deleting PKI anchors
- **WHEN** the reset removes a local IPA-signed certificate and its key
- **THEN** that certificate is revoked using its serial number
- **AND** the issuing CA, CA ACL, and certificate profiles are not deleted
