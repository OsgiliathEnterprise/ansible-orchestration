# Design

## Context

The existing role restarts CoreDNS after Calico installation, but it does not repair the
kubeadm Corefile after the IPA CA rollover. The live failure had two separate layers:
the `/etc/resolv.conf` stub caused forwarding loops, and the old `192.168.0.0/16` pod
range overlapped the physical IDM/host network. The inventory now uses `10.244.0.0/16`;
`10.96.0.0/12` remains the service CIDR and must not be reused for pods.

## Goals / Non-Goals

**Goals:**

- Make the explicit IDM upstream persistent after PKI swaps.
- Avoid unnecessary CoreDNS restarts on steady-state reconverges.
- Preserve the existing explicit-kubeconfig and rollout-gate conventions.

**Non-Goals:**

- No host-network CoreDNS deployment.
- No change to the Kubernetes service CIDR or securehost DNS role.
- No worker FQDN readiness-query fix in this change.
- No full reset as part of applying this role change.

## Decisions

### D1 — Forward directly to IDM

Replace the default `forward . /etc/resolv.conf` upstream with
`forward . {{ orchestration_idm_ip }}`. Do not copy the node's resolver stub into the
CoreDNS pod. If the IDM address changes, reconcile the existing forward upstream rather
than adding a second forward directive.

### D2 — Run after PKI and data-plane stabilization

Include the recovery after the existing Calico CA recovery in `ipa-pki-swap.yml`, when
the API is healthy and the post-swap CA bundle is available. Skip cleanly when CoreDNS is
not installed instead of creating incomplete Kubernetes objects.

### D3 — Fingerprint both inputs to the rollout

Compute a stable digest from the current CA bundle and desired Corefile, and store it in
the Deployment pod-template annotation. Patch only when that annotation differs. This
covers both CA rotations and upstream/Corefile changes while making an unchanged
reconverge a no-op.

### D4 — Verify the new rollout, not the old one

Poll with the explicit admin kubeconfig and context. Require current `observedGeneration`,
all desired replicas updated and available, and zero unavailable replicas. A timeout must
name CoreDNS and include the last deployment/pod evidence.

## Risks / Trade-offs

- kubeadm or another operator may rewrite the ConfigMap; the post-PKI-swap reconciliation
  deliberately restores the contract on each relevant converge.
- CoreDNS readiness alone does not prove Internet forwarding. Validation must include a
  public lookup and a private lookup through the cluster DNS service after rollout.
