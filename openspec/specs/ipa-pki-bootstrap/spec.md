# IPA PKI Bootstrap

## Purpose

After `kubeadm init`, swap the kubeadm-generated PKI with certificates signed by the FreeIPA `kubernetes-ca` sub-CA. This includes the API server certificate, front-proxy client certificate, kubelet client certificate, and service account key, ensuring all Kubernetes control plane components trust the IPA CA.

## Requirements

### Requirement: IPA PKI bootstrap runs unconditionally on masters
The IPA PKI bootstrap tasks SHALL execute on every master host without requiring a boolean toggle.

#### Scenario: IPA PKI runs on masters
- **WHEN** the role runs and the host is in `kube_masters_group`
- **THEN** IPA PKI infrastructure setup executes
- **THEN** IPA PKI certificate swap executes

### Requirement: Kubernetes CA certificate is available on master
The master SHALL have both FreeIPA CA certificates available for the two-CA model: the cluster
trust anchor CA (`kubernetes-ca`, CA #1) at `/etc/kubernetes/pki/ca.crt.new` and the client CA
(`kubeclusteradm`, CA #2) at `/etc/kubernetes/pki/ca.crt.kubeclusteradm`.

#### Scenario: CA #1 certificate is downloaded
- **WHEN** the PKI swap runs on the master
- **THEN** the `kubernetes-ca` (CA #1) CA certificate is fetched from the IPA server (delegated) and installed at `/etc/kubernetes/pki/ca.crt.new`

#### Scenario: CA #2 certificate is downloaded
- **WHEN** the PKI swap runs on the master
- **THEN** the `kubeclusteradm` (CA #2) CA certificate is fetched from the IPA server (delegated) and installed at `/etc/kubernetes/pki/ca.crt.kubeclusteradm`

### Requirement: Kubernetes CA is installed as the cluster trust anchor
The master SHALL install the `kubernetes-ca` (CA #1) certificate as the cluster trust anchor.

#### Scenario: Trust anchor is CA #1
- **WHEN** the PKI swap installs the trust anchor
- **THEN** `/etc/kubernetes/pki/ca.crt` contains the `kubernetes-ca` (CA #1) CA certificate only

### Requirement: API server serving certificate is IPA-signed
The master SHALL request and install the API server serving certificate signed by the
`kubernetes-ca` (CA #1) CA, so the cluster trust anchor validates it.

#### Scenario: Serving certificate is CA #1-signed
- **WHEN** the API server certificate is requested
- **THEN** it is issued by the `kubernetes-ca` (CA #1) CA with the `kubeAdministrators` profile and principal `HTTP/apiserver.kubernetes.osgiliath.test`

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

### Requirement: Front-proxy sub-CA (CA #3) is provisioned with least-privilege ACL
The system SHALL provision a dedicated FreeIPA lightweight sub-CA named `kubernetes-front-proxy-ca` (CA #3), install its certificate at `/etc/kubernetes/pki/front-proxy-ca.crt` on the master, and configure `kubernetes-front-proxy-ca-acl` without `usercat=all` or `servicecat=all` so only explicitly granted principals may request front-proxy certificates.

#### Scenario: CA #3 replaces kubeadm front-proxy CA on master
- **WHEN** the PKI bootstrap runs on the master
- **THEN** FreeIPA hosts lightweight CA `kubernetes-front-proxy-ca` linked to static-subject profile `kubeFrontProxy` (`CN=front-proxy-client, O=system:kube-front-proxy`)
- **THEN** `/etc/kubernetes/pki/front-proxy-ca.crt` contains the `kubernetes-front-proxy-ca` certificate

#### Scenario: Unprivileged users and worker nodes cannot request front-proxy certs
- **WHEN** `kubernetes-front-proxy-ca-acl` is inspected in FreeIPA
- **THEN** neither `User category: all` nor `Service category: all` is enabled, and worker nodes are not members of `Hosts:`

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

### Requirement: Kubelet client certificate is IPA-signed
The master SHALL request and install the kubelet client certificate signed by the
`kubeclusteradm` (CA #2) CA.

#### Scenario: Kubelet client certificate is CA #2-signed
- **WHEN** the kubelet client certificate is requested
- **THEN** it is issued by the `kubeclusteradm` (CA #2) CA with the `kubeAdministrators` profile and principal `host/master.osgiliath.test`

### Requirement: Admin user principal is created via native ipauser module
The `kubeclusteradm` IPA user principal SHALL be created via the `freeipa.ansible_freeipa.ipauser` Ansible module and SHALL NOT use a shell-based `ipa user-add` command. The principal SHALL be created with first name `kube`, last name `ClusterAdmin`, the configured admin email address, and the realm password.

#### Scenario: Principal is created when missing
- **WHEN** the role runs on the IPA server and the `kubeclusteradm` principal does not exist
- **THEN** the principal is created via the `freeipa.ansible_freeipa.ipauser` module with first name `kube`, last name `ClusterAdmin`, the configured admin email address, and the realm password

#### Scenario: Principal creation is idempotent
- **WHEN** the role runs on the IPA server and the `kubeclusteradm` principal already exists
- **THEN** no error is raised and the task reports that the principal is already present

#### Scenario: No shell user-add for admin principal
- **WHEN** the role runs
- **THEN** no shell-based `ipa user-add` command is executed to create the `kubeclusteradm` principal

### Requirement: Admin user certificate is IPA-signed
The admin user certificate SHALL be requested from the `kubernetes-ca` via the `freeipa.ansible_freeipa.ipacert` module instead of being locally signed with the kubeadm-generated CA key.

#### Scenario: Admin cert is IPA-signed
- **WHEN** the role runs and `kubeadm.crt` does not exist
- **THEN** a private key is generated at `{{ kube_credential_folder }}/kubeadm.pem`
- **THEN** a CSR is generated with CN `kubeClusteradm` and `O=clusterAdministrators`
- **THEN** the certificate is requested via `ipacert` module with `ca=kubernetes-ca`
- **THEN** the signed certificate is placed at `{{ kube_credential_folder }}/kubeadm.crt`

#### Scenario: Admin cert already exists
- **WHEN** the role runs and `kubeadm.crt` already exists
- **THEN** no new certificate request is performed

### Requirement: SA key is generated locally
The system SHALL generate a private key for service account token signing at `/etc/kubernetes/pki/sa.key`.

#### Scenario: SA key is generated
- **WHEN** the role runs and `sa.key` does not exist
- **THEN** an ECDSA private key is generated at `/etc/kubernetes/pki/sa.key`

### Requirement: Certificate requests use ipacert module
All certificate requests SHALL use the `freeipa.ansible_freeipa.ipacert` Ansible module and SHALL NOT use shell-based `ipa cert-request` commands.

#### Scenario: No shell cert requests
- **WHEN** the role runs
- **THEN** all certificate requests are performed via `freeipa.ansible_freeipa.ipacert` module calls
- **THEN** no `ipa cert-request` shell commands are executed

### Requirement: IPA PKI swap runs after kubeadm init
The IPA PKI certificate generation and swap tasks SHALL complete after the `kubeadm init` command has succeeded.

#### Scenario: Correct execution order
- **WHEN** the role runs
- **THEN** `kubeadm init` completes successfully with its own PKI
- **THEN** IPA PKI tasks generate certificates and swap into `/etc/kubernetes/pki/`
- **THEN** component configs are patched to trust the IPA CA
- **THEN** the API server static pod is restarted to pick up new certificates

### Requirement: API server serves traffic after PKI swap
After the static pods are restarted following the PKI certificate swap, the system SHALL verify that the API server is healthy and that its serving certificate chains to the expected trust anchor before proceeding. Readiness polling SHALL be a TLS-validated healthz check against a SAN-matching API address, anchored to the CA the API is expected to present at that point in the sequence.

#### Scenario: API server ready after swap
- **WHEN** the role runs on a master and the API server static pod has been restarted with new certificates
- **THEN** the healthz endpoint returns 200 over a TLS-validated connection anchored to the expected CA (retried until available)
- **THEN** the controller manager holds a fresh leader lease before the swap phase proceeds

#### Scenario: Old-certificate window gate validates against the merged bundle
- **WHEN** the API server is restarted after the kubeconfig and manifest edits, before the IPA-signed serving certificate exists
- **THEN** the readiness gate validates the presented serving certificate against the merged CA bundle (kubeadm + IPA)
- **THEN** the gate passes whether the API presents the old or the new serving certificate

#### Scenario: New-certificate gate asserts the transition completed
- **WHEN** the API server is restarted to pick up the IPA-signed serving certificate
- **THEN** the readiness gate validates the presented serving certificate against the IPA CA only
- **THEN** the gate passes only when the running server presents the new certificate

#### Scenario: Gate failure surfaces a diagnostic and fails the run
- **WHEN** the readiness gate observes that the API server still presents the old (kubeadm) serving certificate after the restart window elapses
- **THEN** the task reports which certificate is presented, its issuer, and the expected issuer before failing the playbook

#### Scenario: Post-swap stabilization is a single validated gate
- **WHEN** the PKI swap phase confirms the cluster is stable after kubeconfig and URL re-pointing
- **THEN** a single TLS-validated healthz check anchored to the IPA CA confirms the API is healthy and presents the IPA-CA-anchored serving certificate

### Requirement: Node join validates the presented CA before joining
A node SHALL NOT execute `kubeadm join` until it has verified that the master's kube-apiserver serves a certificate chain rooted at the expected trust anchor. The check SHALL be a TLS-validated connection from the node to the API server address, anchored to the CA bundle the node is expected to trust after the PKI swap (the IPA CA). Join-time verification SHALL use the same join-time hash computation as the join command so that a mismatch between the presented chain and the join configuration fails before any cluster state is written.

#### Scenario: Node joins only against an IPA-anchored API
- **WHEN** a node reaches the join phase after the master's PKI swap has completed
- **THEN** the node validates a TLS connection to the API server anchored to the IPA CA before running `kubeadm join`
- **THEN** the join proceeds only when the presented serving certificate chains to the IPA CA

#### Scenario: Join is refused when the API still presents the old chain
- **WHEN** a node reaches the join phase but the master's API server still serves the pre-swap (kubeadm) serving certificate
- **THEN** the TLS validation anchored to the IPA CA fails and `kubeadm join` is not executed

### Requirement: Admin cert is verifiable as IPA-signed
A testinfra test SHALL verify that the admin certificate at `/home/kubecreds/kubeadm.crt` was issued by the IPA `kubernetes-ca`.

#### Scenario: Admin cert issuer check
- **WHEN** the test runs on the master host
- **THEN** the certificate's issuer matches the `kubernetes-ca` in IPA

### Requirement: kubectl can query the cluster with admin cert
A testinfra test SHALL verify that `kubectl` can successfully query the cluster.

#### Scenario: kubectl get nodes succeeds
- **WHEN** the test runs on the master host
- **THEN** `kubectl get nodes` returns at least one node

### Requirement: Stale kubeadm state cleanup runs during teardown
Stale kubeadm configuration files SHALL be cleaned during the reset phase, not during the install phase.

#### Scenario: Stale state cleaned on reset
- **WHEN** `reset_kube` is true
- **THEN** stale kubeadm config files (`admin.conf`, `controller-manager.conf`, `scheduler.conf`, `boottstrap-token.conf`, `kubelet.conf`, `pki/`) are removed before `kubeadm reset -f`

#### Scenario: No stale cleanup on fresh install
- **WHEN** `reset_kube` is false or undefined
- **THEN** no kubeadm state cleanup is performed in `kube-install.yml`

### Requirement: API server and controller-manager trust the IPA CA
The master SHALL point the API server and controller-manager at a client CA bundle
(`/etc/kubernetes/pki/ca-bundle.crt`) that contains both the `kubeclusteradm` (CA #2) and
`kubernetes-ca` (CA #1) CA certificates.

#### Scenario: Client CA bundle is the two-CA merged bundle
- **WHEN** the client CA is installed
- **THEN** `/etc/kubernetes/pki/ca-bundle.crt` contains the `kubeclusteradm` (CA #2) CA certificate followed by the `kubernetes-ca` (CA #1) CA certificate

#### Scenario: API server uses the client CA bundle
- **WHEN** the API server static pod is patched
- **THEN** `--client-ca-file` points at `/etc/kubernetes/pki/ca-bundle.crt`

#### Scenario: Controller-manager uses the client CA bundle as root CA
- **WHEN** the controller-manager static pod is patched
- **THEN** `--root-ca-file` points at `/etc/kubernetes/pki/ca-bundle.crt`

### Requirement: Scheduler trusts the IPA CA
The master SHALL point the scheduler at the two-CA client CA bundle.

#### Scenario: Scheduler root CA is the client CA bundle
- **WHEN** the scheduler static pod is patched
- **THEN** `--root-ca-file` points at `/etc/kubernetes/pki/ca-bundle.crt`

### Requirement: Kubeadm self-signed CA fully retired after the swap
Once the IPA PKI swap completes, the master SHALL hold no persistent trace of the kubeadm
self-signed CA: the retained certificate (`/etc/kubernetes/pki/ca.crt.kubeadm`) and its
private key (`/etc/kubernetes/pki/ca.key`) are removed, kube-controller-manager no longer
signs CSRs under it, and no component trusts it. The steady-state trust surface is exactly
the two IPA-issued CAs.

#### Scenario: CSR cluster signing disabled in the KCM manifest
- **WHEN** the swap patches `/etc/kubernetes/manifests/kube-controller-manager.yaml`
- **THEN** the `--cluster-signing-cert-file` and `--cluster-signing-key-file` flags carry no reference to `ca.crt.kubeadm` or `ca.key` (emptied, so the CSR signers stay disabled)

#### Scenario: Kubeadm CA artifacts deleted at end of swap
- **WHEN** the swap completes on the master
- **THEN** `/etc/kubernetes/pki/ca.crt.kubeadm` and `/etc/kubernetes/pki/ca.key` do not exist
- **AND** the transient gate anchor, a run-scoped temporary file created only while the old-cert window is open, has been removed at its minted path regardless of its generated name

#### Scenario: Transient old-cert window during the swap
- **WHEN** a fresh cluster's API still presents the kubeadm-signed serving cert mid-swap
- **THEN** the readiness gate MAY trust the kubeadm CA only through the run-scoped temporary anchor while `ca.crt.kubeadm` exists, and must fall back to a bundle-only anchor once the retained file is absent

#### Scenario: Re-converge after retirement
- **WHEN** the role converges again with the kubeadm CA already retired
- **THEN** the backup, gate-anchor slurp and deletion tasks all report no change and none fails (the anchor mint task is skipped because the old-cert window is closed), and `ca.crt.kubeadm` is not re-created from the swapped-in IPA CA

### Requirement: Pre-existing Calico/Tigera workloads trust the post-swap CA
After the PKI swap replaces `/etc/kubernetes/pki/ca.crt` and restarts
control-plane static pods, the system SHALL restart the pre-existing
`calico-node` DaemonSet in `calico-system` so each node re-materializes the
post-swap in-cluster CA. The restart SHALL update
`updateStrategy.rollingUpdate.maxUnavailable` from
`calico_recovery_max_unavailable` in the same patch as the
CA-fingerprint-based trigger. The default value is `100%`; a serial `1` value
remains selectable per scenario. The trigger SHALL run only when the workload
does not reflect the current post-swap CA.

#### Scenario: calico-node pods refreshed after swap
- **WHEN** the PKI swap has completed, control-plane components report Ready,
  and the current CA fingerprint differs from the template's `restartedAt`
  annotation
- **THEN** the system patches the annotation and selected update strategy so
  each pod mounts the post-swap in-cluster CA
- **THEN** a Ready `calico-node` pod is present on every node before converge
  completes

#### Scenario: Default parallel recovery
- **WHEN** a multi-node cluster uses the default recovery strategy
- **THEN** the DaemonSet reports `maxUnavailable: 100%`
- **THEN** the pods are replaced concurrently rather than in a strict
  one-at-a-time order

#### Scenario: Serial recovery is selectable
- **WHEN** a scenario sets `calico_recovery_max_unavailable` to `1`
- **THEN** the DaemonSet reports `maxUnavailable: 1`
- **THEN** the pods are replaced one at a time

#### Scenario: Recovery is idempotent
- **WHEN** converge runs again with an unchanged post-swap CA
- **THEN** the patch is a no-op and no `calico-node` pod is replaced

#### Scenario: CA rotation re-triggers recovery
- **WHEN** the post-swap CA changes after a previous recovery
- **THEN** the workload restarts again to consume the new CA

#### Scenario: Calico is absent
- **WHEN** no `calico-node` DaemonSet exists in `calico-system`
- **THEN** recovery is skipped
- **THEN** the system does not create a DaemonSet

### Requirement: Converge waits for per-node CNI readiness after swap
After triggering the `calico-node` restart, the system SHALL wait for a Ready
pod on every node. On timeout it SHALL fail with structured evidence:
the nodes lacking a Ready pod (or an all-nodes-covered marker), DaemonSet
generation and observed-generation values, desired/updated/ready counts, and
one line for every non-Ready pod containing its node, phase, Ready-condition
message, and latest Event reason and message.

#### Scenario: calico-node deployed to all nodes
- **WHEN** the rolling restart has completed after the swap
- **THEN** a `calico-node` pod exists and is Ready on each node (master and
  workers) before converge completes

#### Scenario: CNI not ready in time
- **WHEN** a `calico-node` pod has not become Ready on some node within the
  readiness timeout
- **THEN** converge fails with an error naming the affected node or nodes
- **THEN** the error includes the required structured evidence

#### Scenario: Controller lag
- **WHEN** the rollout times out and `status.observedGeneration` is behind
  `metadata.generation`
- **THEN** the failure report displays both values so controller lag is
  distinguishable from stalled pod initialization

#### Scenario: Pod initialization fails
- **WHEN** a non-Ready `calico-node` pod has a CNI or image-pull Event
- **THEN** the failure identifies its node, phase, Ready-condition message,
  and latest Event reason and message

#### Scenario: Failure evidence contains partial objects
- **WHEN** a referenced pod, Event, or DaemonSet status field is absent
- **THEN** the failure report uses an explicit placeholder for that field
- **THEN** evidence collection does not replace the rollout timeout with a
  template error

### Requirement: kubeclusteradm CA (CA #2) is provisioned on the IPA server
The IPA server SHALL host a second CA named `kubeclusteradm` (CA #2) that signs client
certificates, mirroring the `kubernetes-ca` (CA #1) bootstrap.

#### Scenario: CA #2 is created
- **WHEN** the PKI bootstrap runs
- **THEN** a FreeIPA CA `CN=kubeclusteradm` exists on the IPA server

#### Scenario: CA #2 ACL allows all user principals
- **WHEN** the CA #2 ACL is created
- **THEN** it allows `usercat=all`

#### Scenario: CA #2 is linked to the client cert profiles
- **WHEN** the CA #2 ACL is linked to profiles
- **THEN** the global profiles `kubeAdministrators` (O=system:masters) and `kubernetesNodes` (O=system:nodes) are linked to the CA #2 ACL

#### Scenario: CA #2 has no IP-SAN DNS records
- **WHEN** the CA #2 bootstrap runs
- **THEN** no DNS A or PTR records are created for the `kubeclusteradm` CA (its self-signed CA certificate carries no IP SANs)

#### Scenario: CA #2 ACL contains all cluster hosts
- **WHEN** the CA #2 ACL host grants run (master-only, delegated to the IPA server)
- **THEN** the `kubeclusteradm` CA ACL contains every cluster host (the IPA server, the master, and all nodes), so host-principal renewals (front-proxy as `host/<master>`, node-client as `host/<node>`) are allowed despite `usercat=all` not covering host principals

### Requirement: Controller-manager and scheduler client certs are re-issued by the kubeclusteradm CA
The kubeadm-generated controller-manager and scheduler client certificates are signed by the
kubeadm CA (CA #0), which the two-CA client CA bundle does not include; the master SHALL
re-issue both client certificates from the `kubeclusteradm` (CA #2) CA so they are trusted by
the new client CA bundle. The exact `system:masters` subjects SHALL be reproduced with static
certificate profiles (`kubeControllerManager`, `kubeScheduler`) linked to the CA #2 ACL, since
the CSR's CN is constrained by the host-principal check and the profile rewrites the issued
subject. Each component's re-issue SHALL be independently gated on the issuer of the client
certificate embedded in its own conf, so neither component's gate result SHALL skip the other
component's re-issue.

#### Scenario: Static-subject profiles are linked to the CA #2 ACL
- **WHEN** the CA #2 ACL is linked to profiles
- **THEN** the global profiles `kubeControllerManager` (subject `CN=system:kube-controller-manager, O=system:masters`) and `kubeScheduler` (subject `CN=system:kube-scheduler, O=system:masters`) are linked to the CA #2 ACL

#### Scenario: Controller-manager client cert is CA #2-signed with the exact subject
- **WHEN** the controller-manager client certificate is re-issued
- **THEN** it is issued by the `kubeclusteradm` (CA #2) CA with the `kubeControllerManager` profile and subject `CN=system:kube-controller-manager, O=system:masters`

#### Scenario: Scheduler client cert is CA #2-signed with the exact subject
- **WHEN** the scheduler client certificate is re-issued
- **THEN** it is issued by the `kubeclusteradm` (CA #2) CA with the `kubeScheduler` profile and subject `CN=system:kube-scheduler, O=system:masters`

#### Scenario: Client credentials are embedded for the scheduler
- **WHEN** the re-issued client credentials are installed
- **THEN** `controller-manager.conf` and `scheduler.conf` carry the CA #2 client certificate and key (embedded as base64 `client-certificate-data` / `client-key-data` for the scheduler static pod, which mounts only its conf), and both static pods are restarted

#### Scenario: Re-issue is independently gated per component
- **WHEN** the re-issue gate for one component runs
- **THEN** it is decided from the issuer of the client certificate embedded in that component's own conf (`controller-manager.conf` / `scheduler.conf`), and neither component's gate result skips the other component's re-issue

#### Scenario: Partial failure is repaired on re-converge
- **WHEN** a re-converge runs and `controller-manager.conf` already carries a CA #2-signed client certificate but `scheduler.conf` still carries a CA #0-signed client certificate
- **THEN** the controller-manager re-issue is skipped and the scheduler re-issue runs

#### Scenario: Completed re-issue is skipped without churn
- **WHEN** a re-converge runs and a component's conf already carries a CA #2-signed client certificate
- **THEN** that component's key/CSR/cert are not regenerated, its conf is not re-embedded, and its static pod is not restarted

### Requirement: PKI swap verification runs after the admin credential re-issue
The `ipa-pki-swap` verification tasks (controller-manager lease gate, node Ready gate) and the
`kubeclusteradm` admin `kubectl get nodes` verification SHALL run after `admin-user.yml` has
re-issued the admin client cert from CA #2 and re-embedded it in `admin.conf`, because the new
client CA bundle no longer trusts the previous (CA #0-issued) admin cert.

#### Scenario: Swap gates authenticate with a CA #2 admin cert
- **WHEN** the PKI swap verifies cluster health
- **THEN** `main.yml` has run `admin-user.yml` (admin cert re-issue + `admin.conf` re-embed) before `ipa-pki-swap.yml`, so the gate tasks authenticate with a CA #2-issued admin cert

#### Scenario: Admin `kubectl` verification runs after the re-embed
- **WHEN** the `kubeclusteradm` admin credential is verified with `kubectl get nodes`
- **THEN** the verification runs at the end of `admin-user.yml`, after the CA #2 cert has been re-embedded in `admin.conf`

### Requirement: Master kubelet client cert is wired into kubelet.conf
The master SHALL point `/etc/kubernetes/kubelet.conf` at the CA #2-signed
`apiserver-kubelet-client.{crt,key}` so the master kubelet authenticates with a cert trusted by
the two-CA client CA bundle, and SHALL restart the kubelet after the PKI swap so the post-swap
trust anchor and client credentials take effect.

#### Scenario: kubelet.conf references the CA #2-signed client cert
- **WHEN** the kubelet client certificate is requested from CA #2
- **THEN** `/etc/kubernetes/kubelet.conf` `client-certificate` and `client-key` point at `/etc/kubernetes/pki/apiserver-kubelet-client.{crt,key}`

#### Scenario: Kubelet restarts after the swap
- **WHEN** the PKI swap completes on the master
- **THEN** the master's kubelet is restarted (gated on the `apiServerOverride` block change, so a re-converge does not churn it) and the master node reports Ready before the Calico data-plane recovery runs

### Requirement: The master kubelet unit does not bootstrap a client cert
The master kubelet unit SHALL NOT keep the kubeadm bootstrap mechanism (`--bootstrap-kubeconfig` from the
package drop-in), because with `rotateCertificates` enabled the kubelet bootstraps a client cert signed by
the original kubeadm CA — which the two-CA client bundle no longer trusts — leaving the master node
`NotReady` after the swap.

#### Scenario: Bootstrap drop-in removed and clean unit in place
- **WHEN** the master's kubelet client certificate is requested from CA #2
- **THEN** the package drop-in carrying `--bootstrap-kubeconfig` is removed and a clean drop-in runs the
  kubelet with `/etc/kubernetes/kubelet.conf` (IPA cert) only, no bootstrap, no rotation, and a pinned
  `--node-ip`

#### Scenario: Rotation disabled and stale store removed
- **WHEN** the bootstrap mechanism is removed
- **THEN** `rotateCertificates` is disabled in the kubelet `config.yaml` and the stale `/var/lib/kubelet/pki`
  store and the orphaned `bootstrap-kubelet.conf` are removed

#### Scenario: Kubelet restarts only when the unit or credentials changed
- **WHEN** the master's kubelet unit or client credentials were modified
- **THEN** the kubelet is restarted to pick up the new unit and credentials, and a re-converge where nothing
  changed does not restart it

### Requirement: Master kubelet x509 client authentication trusts the merged CA bundle
The master's kubelet configuration SHALL authenticate API-server-proxied client
certificates against the merged CA bundle (`/etc/kubernetes/pki/ca-bundle.crt`,
`kubeclusteradm` CA #2 + `kubernetes-ca` CA #1), so that the `apiserver-kubelet-client`
certificate re-issued under CA #2 by the PKI swap is accepted.

#### Scenario: clientCAFile points at the bundle
- **WHEN** the IPA PKI swap completes on the master
- **THEN** `/var/lib/kubelet/config.yaml` sets `authentication.x509.clientCAFile` to `/etc/kubernetes/pki/ca-bundle.crt`
- **THEN** the kubelet has been restarted after the patch changed the file

#### Scenario: proxied subresources authenticate
- **WHEN** the API server proxies `kubectl exec`, `kubectl logs`, or `kubectl port-forward` to the master's kubelet using the CA #2-issued `apiserver-kubelet-client` certificate
- **THEN** the kubelet accepts the request instead of answering `401 Unauthorized`

#### Scenario: Re-converge does not churn the kubelet
- **WHEN** the role converges again with the bundle already referenced by `clientCAFile`
- **THEN** the patch task reports no change and kubelet is not restarted

### Requirement: CA ACL host grants precede any self-enrollment
The CA ACL host grants that authorize kube hosts to self-enroll (`kubernetes-ca-acl`, `kubeclusteradm-acl`) SHALL be applied on the IPA server within the CA provisioning chain — after the two CAs and their profiles exist and **before** any master or worker self-enrollment task runs. The profile user category does not cover host principals, so self-enrollment MUST NOT rely on a later task for these grants.

#### Scenario: Fresh converge grants hosts before join
- **WHEN** a fresh converge provisions the cluster and reaches the first node (or master) certificate self-enrollment
- **THEN** every kube host that will self-enroll is already a member of the relevant CA ACL, and the enrollment succeeds without any admin-identity fallback

#### Scenario: Late grant is repaired on next converge
- **WHEN** a host is added to the inventory after the CA chain last ran and its ACL grant is missing
- **THEN** the pre-join CA-ACL step of the next converge adds the host before its self-enrollment runs, using the check-then-add pattern (no failure when already a member)

#### Scenario: Grants do not stall on absent nodes
- **WHEN** the CA-ACL grant step runs during the CA chain on the IPA server
- **THEN** it authenticates with the IPA server's own admin scratch ticket and does not depend on any kube host being reachable

### Requirement: Stuck calico-node pods escalate to a Calico control-plane restart
When `calico-node` pods remain stuck not-Ready after the first readiness poll
following the post-swap restart trigger, the recovery escalation SHALL restart
the Calico control plane in `calico-system` (`calico-typha`,
`calico-kube-controllers`) before deleting the stuck pods, then re-poll
readiness. The restart SHALL be label-discovered (no-op when absent) and
disableable via `calico_recovery_restart_typha` without disabling the
stuck-pod deletion.

#### Scenario: Stale-typha confd starvation self-heals
- **WHEN** a `calico-node` pod stays not-Ready because its confd never renders
  `bird.cfg` (starved by a stale `calico-typha` replica) and the first
  readiness poll exhausts its budget
- **THEN** the escalation deletes the `calico-typha` and `calico-kube-controllers`
  pods so their controllers recreate them with a fresh watch cache
- **THEN** the escalation deletes the stuck `calico-node` pods
- **THEN** a Ready `calico-node` pod is present on every node before converge
  completes, with no manual intervention

#### Scenario: Typha absent (single-node or typha-less install)
- **WHEN** the escalation fires and no pod matches the `calico-typha` or
  `calico-kube-controllers` label selectors
- **THEN** the control-plane restart step is a no-op
- **THEN** the stuck-pod deletion still proceeds

#### Scenario: Control-plane restart opted out
- **WHEN** a scenario sets `calico_recovery_restart_typha` to `false`
- **THEN** the escalation deletes only the stuck `calico-node` pods
- **THEN** the second readiness poll and the failure-evidence behavior are
  unchanged

#### Scenario: Green converge does not touch the control plane
- **WHEN** the first readiness poll succeeds (all `calico-node` pods Ready)
- **THEN** no `calico-typha` or `calico-kube-controllers` pod is deleted

#### Scenario: Escalation outcome in failure evidence
- **WHEN** the escalation (control-plane restart and pod deletions included)
  still leaves a `calico-node` pod not-Ready within the second poll budget
- **THEN** converge fails with the existing structured evidence
- **THEN** the report records whether the Calico control-plane restart fired,
  distinguishing a pod-deletion-only attempt from a full escalation

### Requirement: Reset preserves IPA PKI infrastructure
When `reset_kube` is true, the role SHALL NOT delete the `kubernetes-ca`, `kubeclusteradm`, or `kubernetes-front-proxy-ca` CAs, their CA ACLs, or existing global certificate profiles (`kubeAdministrators`, `kubernetesNodes`, `kubeControllerManager`, `kubeScheduler`, `kubeFrontProxy`). Existing IPA PKI infrastructure SHALL remain available for certificate issuance, worker CA fetches, and external front-proxy trust after the Kubernetes rebuild.

#### Scenario: Existing CA and profiles survive reset
- **WHEN** `reset_kube` is true on a cluster with existing `kubernetes-ca`, `kubeclusteradm`, and `kubernetes-front-proxy-ca` CAs and certificate profiles
- **THEN** the CAs, their CA ACLs, and the existing profiles are not deleted
- **AND** workers can fetch the CA certificates needed for join

### Requirement: Reset amends IPA PKI state in place
When reset finds drift in required certificate profiles, CA/ACL/profile links, or host grants, the role SHALL amend the existing objects and add only missing required relationships. It SHALL create only missing required objects, SHALL NOT delete and recreate existing profiles or CAs, and SHALL report no duplicate-entry failure when reconciliation is repeated.

#### Scenario: Drifted profile is amended without recreation
- **WHEN** an existing required certificate profile differs from its desired definition
- **THEN** the role amends that profile in place while preserving its identity and existing CA/ACL relationships
- **AND** a subsequent reconciliation reports no duplicate-entry failure

#### Scenario: Missing profile link is repaired
- **WHEN** a required certificate profile is not linked to the `kubeclusteradm` CA ACL
- **THEN** the role adds the missing profile link without recreating the profile or CA

#### Scenario: Missing host grant is repaired without broad replacement
- **WHEN** a kube host is missing from the required CA ACL host grants
- **THEN** the role adds that host grant while preserving existing grants and profiles

### Requirement: kubeadm-config ConfigMap stays synchronized with swapped PKI flags
After control-plane stabilization, the master SHALL reconcile `ClusterConfiguration` in ConfigMap `kube-system/kubeadm-config` so `apiServer.extraArgs` and `controllerManager.extraArgs` match the post-swap static-pod flags (`client-ca-file`, `root-ca-file`, `requestheader-allowed-names`, and emptied `cluster-signing-*-file`), using map form for kubeadm v1beta3 and list form for v1beta4.

#### Scenario: kubeadm-config matches on-disk static pod manifests
- **WHEN** the PKI swap completes on the master
- **THEN** `kube-system/kubeadm-config` reflects `ca-bundle.crt`, emptied `cluster-signing-cert-file`/`cluster-signing-key-file`, and the active `requestheader-allowed-names` value, and re-converge reports no change
