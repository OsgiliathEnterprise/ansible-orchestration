# kube-node-join — Delta

## MODIFIED Requirements

### Requirement: Node join waits for API server readiness

A worker node SHALL wait until the Kubernetes API server reports healthy before configuring kubelet
credentials and starting the kubelet. The readiness gate SHALL poll
`https://<api>:<kube-port>/healthz`, where `<kube-port>` is the configured API service port
(`orchestration_kube_port`, default 6443) — every API endpoint used by the join block SHALL honor
that variable, never a hardcoded 6443, so clusters serving the API on another port (e.g. 443) gate
correctly. The readiness gate SHALL verify the API server's serving certificate chains to the
node's own trust anchor, and the trust anchor SHALL be installed on the node from FreeIPA before
the gate runs.

#### Scenario: Join gated on healthz

- **WHEN** a worker node is ready to join but the API server is not yet reachable
- **THEN** the join step retries until `https://<api>:<orchestration_kube_port>/healthz` returns 200
- **THEN** kubelet credentials are configured only after readiness is confirmed

#### Scenario: Non-default API port gates correctly

- **WHEN** the cluster is configured with `orchestration_kube_port: 443` and the API listens only
  on 443
- **THEN** the readiness gate and every probe in the join block poll port 443
- **THEN** no join-block probe targets 6443

#### Scenario: Readiness gate verifies TLS trust against the node's own CA

- **WHEN** a worker node runs the API readiness gate
- **THEN** the healthz poll verifies the API server's serving certificate against the node's
  locally installed trust anchor
- **THEN** the gate passes only when the API is reachable and its certificate chains to that trust
  anchor
- **THEN** the trust anchor verified by the gate is the same CA the node commits to its kubelet
  configuration

#### Scenario: Trust anchor mismatch fails fast at the gate

- **WHEN** the API server serves a certificate that does not chain to the node's trust anchor (e.g.
  the master was re-initialized after the node's anchor was fetched)
- **THEN** the readiness gate fails with a TLS verification error at the top of the join block
- **THEN** no drop-in surgery, kubelet state reset, or kubelet restart occurs before the failure
  surfaces

#### Scenario: Trust anchor survives node state reset

- **WHEN** the join block resets kubeadm state after the readiness gate passes (the reset wipes
  `/etc/kubernetes/pki/`)
- **THEN** the trust anchor is reinstalled on the node from the verified fetch before kubelet
  configuration proceeds
- **AND** kubelet starts with a valid `certificate-authority` file present

## ADDED Requirements

### Requirement: Node registration confirmation gate survives transient module failures

The step confirming the joined node appears in the cluster (`kubernetes.core.k8s_info` for the
`Node` object with the node's own kubeconfig) SHALL treat a module-level failure of a probe attempt
as "not yet registered" and keep retrying within its bounded budget: the `until` condition SHALL
evaluate the resource list defensively (e.g. `resources | default([])`), so a probe that fails at
the module level — the API briefly unavailable during the kubeadm-join window — retries instead of
aborting the play with `'dict' object has no attribute 'resources'`. Only budget exhaustion (no
attempt succeeding) SHALL route into the phase-aware rescue diagnostics. Production evidence: two
nodes that registered successfully (`Successfully registered node`) still produced hard fatals at
this gate when a transient probe error met the unguarded condition.

#### Scenario: Transient probe failure recovers within budget

- **WHEN** a `k8s_info` probe attempt fails at the module level (API briefly unreachable) and a
  later attempt within the retry budget returns the node
- **THEN** the gate passes with the retry attempts visible in task output
- **THEN** the join block does not enter the rescue path

#### Scenario: Persistent absence still produces the rescue diagnosis

- **WHEN** every probe attempt through the full budget fails or returns no node
- **THEN** the gate exhausts its budget and the phase-aware rescue diagnostics run (kubelet journal
  since block start, crictl state, ipa-getcert list)
- **THEN** the failure is not an `until`-condition evaluation crash

