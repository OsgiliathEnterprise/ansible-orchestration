# Spec Delta

## ADDED Requirements

### Requirement: Front-proxy sub-CA (CA #3) is provisioned with least-privilege ACL
The system SHALL provision a dedicated FreeIPA lightweight sub-CA named `kubernetes-front-proxy-ca` (CA #3), install its certificate at `/etc/kubernetes/pki/front-proxy-ca.crt` on the master, and configure `kubernetes-front-proxy-ca-acl` without `usercat=all` or `servicecat=all` so only explicitly granted principals may request front-proxy certificates.

#### Scenario: CA #3 replaces kubeadm front-proxy CA on master
- **WHEN** the PKI bootstrap runs on the master
- **THEN** FreeIPA hosts lightweight CA `kubernetes-front-proxy-ca` linked to static-subject profile `kubeFrontProxy` (`CN=front-proxy-client, O=system:kube-front-proxy`)
- **THEN** `/etc/kubernetes/pki/front-proxy-ca.crt` contains the `kubernetes-front-proxy-ca` certificate

#### Scenario: Unprivileged users and worker nodes cannot request front-proxy certs
- **WHEN** `kubernetes-front-proxy-ca-acl` is inspected in FreeIPA
- **THEN** neither `User category: all` nor `Service category: all` is enabled, and worker nodes are not members of `Hosts:`

### Requirement: API server serving certificate is installed as RFC 8446 fullchain
The master SHALL assemble `/etc/kubernetes/pki/apiserver.crt` as a two-certificate PEM chain containing the issued API server leaf certificate followed by the `kubernetes-ca` (CA #1) certificate, and SHALL upgrade any single-leaf `apiserver.crt` on an already-initialized cluster in-place.

#### Scenario: Serving certificate chains to FreeIPA root CA via /etc/ipa/ca.crt
- **WHEN** a client verifies the TLS handshake on the API server port using only `/etc/ipa/ca.crt` as trust anchor
- **THEN** TLS chain verification succeeds because `kube-apiserver` presents both the leaf certificate and the `kubernetes-ca` intermediate

#### Scenario: Single-leaf serving certificate is upgraded in-place on re-converge
- **WHEN** a live cluster has a valid single-certificate `apiserver.crt` and the role converges without `reset_kube`
- **THEN** `ca.crt` is appended to produce the two-certificate fullchain and `kube-apiserver` reloads it, while subsequent converges report no change

### Requirement: Configured kube_alt_names receive IPA service principals
For every DNS name in `kube_alt_names`, the role SHALL ensure FreeIPA service principal `HTTP/<name>` exists and is managed by the master host before requesting `apiserver.crt`.

#### Scenario: Custom kube_alt_names enroll without SAN privilege error
- **WHEN** `kube_alt_names` declares additional DNS names
- **THEN** `HTTP/<name>` service principals exist in FreeIPA managed by the master and `apiserver.crt` carries each `DNS:<name>` SAN

### Requirement: kubeadm-config ConfigMap stays synchronized with swapped PKI flags
After control-plane stabilization, the master SHALL reconcile `ClusterConfiguration` in ConfigMap `kube-system/kubeadm-config` so `apiServer.extraArgs` and `controllerManager.extraArgs` match the post-swap static-pod flags (`client-ca-file`, `root-ca-file`, `requestheader-allowed-names`, and emptied `cluster-signing-*-file`), using map form for kubeadm v1beta3 and list form for v1beta4.

#### Scenario: kubeadm-config matches on-disk static pod manifests
- **WHEN** the PKI swap completes on the master
- **THEN** `kube-system/kubeadm-config` reflects `ca-bundle.crt`, emptied `cluster-signing-cert-file`/`cluster-signing-key-file`, and the active `requestheader-allowed-names` value, and re-converge reports no change

### Requirement: Front-proxy client certificate is issued by CA #3
The master SHALL request and install `/etc/kubernetes/pki/front-proxy-client.crt` signed by `kubernetes-front-proxy-ca` (CA #3) using static-subject profile `kubeFrontProxy` so its subject `CN=front-proxy-client` matches `--requestheader-allowed-names` and validates against `/etc/kubernetes/pki/front-proxy-ca.crt`.

#### Scenario: Front-proxy client certificate is CA #3-signed with CN=front-proxy-client
- **WHEN** the front-proxy client certificate is requested on the master
- **THEN** it is issued by `kubernetes-front-proxy-ca` (CA #3) with profile `kubeFrontProxy` and carries subject `CN=front-proxy-client`

### Requirement: Kubeadm front-proxy CA key is retired after swap
Once `/etc/kubernetes/pki/front-proxy-ca.crt` is replaced with `kubernetes-front-proxy-ca` (CA #3) and post-swap verification passes, the master SHALL delete `/etc/kubernetes/pki/front-proxy-ca.key` so no kubeadm self-signed front-proxy private key remains on disk.

#### Scenario: Kubeadm front-proxy CA private key is absent after swap
- **WHEN** the PKI swap completes on the master
- **THEN** `/etc/kubernetes/pki/front-proxy-ca.key` does not exist and re-converge reports no change

## REMOVED Requirements

### Requirement: Front-proxy client certificate is IPA-signed
**Reason**: Superseded by dedicated `kubernetes-front-proxy-ca` (CA #3) and `kubeFrontProxy` static-subject profile (`CN=front-proxy-client`) instead of `kubeclusteradm` (CA #2).
**Migration**: Covered by `Requirement: Front-proxy client certificate is issued by CA #3`.
