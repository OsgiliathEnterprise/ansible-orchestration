# Proposal

## Why

Gaps surfaced during the production `reset_kube` re-converge that moved the API server to port 443:

1. The node-registration confirmation gate crashed instead of retrying when `k8s_info` hit a
   transient API failure during the kubeadm-join window (`'dict' object has no attribute
   'resources'`) — two false fatals on nodes that had in fact registered successfully.
2. The join spec (and readiness probes) spoke of the API on 6443; the role supports a configurable
   API port (`orchestration_kube_port`), and the production cluster serves on 443 — the spec must
   track the port everywhere, not hardcode 6443.
3. The role's cross-host `resolved-dns-scoping` contract still encoded the "global route-only
   domains + server ordering, failover will save us" premise that broke production (a publicly
   registered company domain gets a valid NXDOMAIN from the public resolver — no failover). It
   must encode the agreed single-responder model instead: **FreeIPA first, particularly for
   `company_domain`; public (Google) DNS as the fallback for the rest**, enforced by per-link
   exclusive binding and a `Domains=`-free global drop-in.

## What Changes

- Join block: defensive `resources | default([])` on the node-registration gate (already applied
  in code) + port audit so every join-block API endpoint renders `orchestration_kube_port`.
- `resolved-dns-scoping` spec (this role is the contract owner across hosts): rewritten from
  MODIFIED (the capability has no baseline spec yet) to **ADDED** requirements — single responder
  per namespace via per-link binding, fallback-only drop-in, IP-SAN validation depending only on
  the scoped private path, and a **topology-portability** requirement (all bindings derived from
  inventory facts — `preferred_nic`, exposed IP, `*_idm_dns_cidr` — with explicit overrides
  `*_dns_connection`, `*_dns_fallback`, `*_dns_per_link`, so any hardware/NIC/subnet works
  transparently or is specifiable).
- Test expectations updated accordingly (this role owns the end-to-end molecule suite; the two
  companion role changes own their unit-level assertions).

**Out of scope (deliberate):** the `fr_FR.UTF-8` `ipacert` `strptime` locale finding — tracked
here as known context but excluded from this change's requirements/tasks; it is an upstream
collection defect and was descoped during review. Split-horizon public publishing stays a
reverse-proxy-layer concern.

## Impact

- Affected specs: `kube-node-join` (modified), `resolved-dns-scoping` (new capability baseline)
- Affected code: none in this role beyond molecule expectations — role code lives in the
  companion `tcharl.freeipa_server/scope-private-dns-to-idm` and
  `tcharl.ansible_securehost/scope-private-dns-to-idm` changes.
- Validation: full `parallels` cycle (idm + master + node1/node2) proves the contract end-to-end:
  cert issuance with IPA-signed SANs, node joins, all Ready, reconverge all-changed=0.
