## ADDED Requirements

### Requirement: CoreDNS uses the IDM upstream after a PKI swap

After the post-PKI-swap API and data-plane gates pass, the role SHALL reconcile the
existing `coredns` ConfigMap in `kube-system` so its default forward upstream is
`orchestration_idm_ip`. The reconciliation SHALL preserve unrelated Corefile directives,
SHALL replace a loopback or `/etc/resolv.conf` upstream rather than add a duplicate
forward directive, and SHALL use the explicit admin kubeconfig and context. It SHALL NOT
enable host networking.

#### Scenario: kubeadm resolver stub is present
- **WHEN** the Corefile contains `forward . /etc/resolv.conf` or a loopback upstream
- **THEN** the default forward upstream becomes the IDM address
- **THEN** the Kubernetes, cache, loop, and other Corefile directives remain intact

#### Scenario: IDM upstream is already correct
- **WHEN** the Corefile already forwards to `orchestration_idm_ip`
- **THEN** the ConfigMap is not patched and reports no change

#### Scenario: CoreDNS is absent
- **WHEN** the CoreDNS ConfigMap or Deployment does not exist
- **THEN** the recovery skips without creating an incomplete object

### Requirement: CoreDNS rollout is gated by CA and Corefile content

The role SHALL trigger a CoreDNS rollout only when the current post-swap CA bundle or the
desired Corefile differs from the fingerprint recorded in the Deployment pod-template
annotation. The fingerprint SHALL be stable for unchanged inputs. The role SHALL NOT
restart CoreDNS unconditionally on every converge.

#### Scenario: CA rotation triggers recovery
- **WHEN** the post-swap CA bundle changed
- **THEN** a new CoreDNS pod-template fingerprint is applied and a rolling restart occurs

#### Scenario: Unchanged steady state is a no-op
- **WHEN** the CA bundle, desired Corefile, and recorded fingerprint are unchanged
- **THEN** neither the ConfigMap nor the Deployment is patched

### Requirement: CoreDNS recovery waits for complete rollout

After a required rollout, the role SHALL wait until the Deployment reports the current
observed generation, all desired replicas updated and available, and zero unavailable
replicas. Timeout or API failure SHALL produce an explicit CoreDNS failure with the last
available deployment and pod evidence.

#### Scenario: New rollout completes
- **WHEN** the replacement replicas become ready within the configured budget
- **THEN** subsequent converge tasks proceed

#### Scenario: New rollout does not complete
- **WHEN** the generation or replica conditions remain incomplete after the budget
- **THEN** converge fails with CoreDNS-specific evidence instead of silently continuing
