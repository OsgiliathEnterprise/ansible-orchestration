# Proposal

## Why

After the IPA PKI swap, kubeadm's CoreDNS ConfigMap can still forward to
`/etc/resolv.conf`. In pods that file contains the `127.0.0.53` stub, which can cause a
CoreDNS forwarding loop or upstream timeouts. A live recovery proved that explicitly
forwarding to the IDM address restores cluster-local DNS, but the role does not persist
that recovery.

The inventory pod CIDR is now `10.244.0.0/16`, disjoint from the IDM/host `192.168.1.0/24`
network and from the Kubernetes service CIDR `10.96.0.0/12`. This removes the need for a
host-network CoreDNS workaround.

## What Changes

- Reconcile the CoreDNS ConfigMap after the post-PKI-swap API and data-plane gates so its
  default forward upstream is `orchestration_idm_ip`, while preserving the rest of the
  Corefile.
- Trigger a CoreDNS rollout only when the current CA bundle or desired Corefile changes,
  using a stable fingerprint annotation; steady-state reconverges must not restart it.
- Wait for the new deployment generation to become fully available and fail with explicit
  evidence if it does not.
- Keep the recovery in `tcharl.ansible_orchestration`; do not change
  `tcharl.ansible_securehost` or use host networking.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `kube-dns-readiness`: add post-PKI-swap upstream reconciliation, fingerprint-gated
  rollout, and complete rollout verification requirements.

## Impact

- Role tasks under `tasks/certs/` and the `ipa-pki-swap.yml` include graph.
- CoreDNS ConfigMap and Deployment in `kube-system` after a future approved converge.
- Molecule verification should cover the upstream, rollout trigger, and steady-state
  no-op behavior. The worker FQDN readiness-query fix remains a separate change.
