# Design

## Context

This role is the integration point: it owns the cross-host DNS contract (its molecule suite is
what actually exercises FreeIPA-issued certificates and kube joins), the node-join flow, and the
API-port abstraction. The DNS failure chain that drove the contract rewrite (verified against
`resolved.conf(5)` and production):

1. The legacy drop-in put `DNS=<idm> DNS=8.8.8.8 Domains=~<company_domain> ~<reverse>` globally.
   A drop-in cannot bind a domain to one server — every global `DNS=` shares the one `Domains=`
   list.
2. resolved queries global servers in parallel and counts the public resolver's NXDOMAIN as a
   **valid winning answer** (no failover; negative-cached to SOA MINIMUM). For a publicly
   registered domain this shadows the IPA zone on every host.
3. Consequences: IPA's `_validate_san_ips` SOA walk climbs to `.` → "IP SAN unreachable"; kubelet
   client-cert enrollment stalls; kube-proxy cannot resolve `master.<company_domain>` → NotReady
   cascade.
4. Only per-link configuration expresses per-server scoping (NM `ipv4.dns` + `ipv4.dns-search`
   `~` route-only entries). Implementation lives in the companion role changes; this spec fixes
   the contract every host must satisfy.

## Decisions

### D1 — Defensive node-registration gate

`until: node_check.resources | default([]) | length > 0` on the `k8s_info` loop in
`tasks/kube-install-join-node.yml`: a module-level probe failure during the kubeadm-join window
is "not yet registered", retried inside the existing bounded budget; only budget exhaustion
routes into the phase-aware rescue. (Already applied; this change ratifies it in the spec.)

### D2 — Port-awareness as a spec invariant

Every API endpoint in the join block renders `orchestration_kube_port`. Audited: the only
join-block endpoint (`/healthz`) already renders it; no literal `:6443` in the join flow.

### D3 — Single-responder DNS contract, topology-portable

- Private namespace (company domain + private reverse zone) → IPA DNS server **only**
  (per-link exclusive binding); everything else → public fallback (Google by default).
- Global drop-in contributes **only** the fallback: no `Domains=`, no IPA address.
- Both responders always present — neither evicted; ordering/parallelism can no longer matter
  because the namespaces are disjoint by construction.
- Portability is a requirement, not an aspiration: no NIC/connection name may be hard-coded
  anywhere in the stack; derivations come from inventory facts (`preferred_nic` or default route,
  exposed-IP facts, `*_idm_dns_cidr` defaults from the actual subnet) with explicit overrides
  (`*_dns_connection`, `*_dns_fallback`, `*_dns_per_link`) for topologies the defaults can't
  serve — so a cluster on different hardware/NICs converges without DNS-specific configuration.

*Alternative (rejected)*: keep global route-only domains + server ordering — proven to fail for
publicly registered domains (production incident); rejected earlier: publishing internal records
to a public zone converts NXDOMAIN into positive-but-wrong answers (split-horizon at the proxy is
complementary, not a substitute).

### D4 — Locale pinning descoped

The `ipacert` locale sensitivity (`strptime` under `fr_FR.UTF-8`) is an upstream collection
defect; per review it is recorded as context but not required by this change (no tasks, no
requirement, no molecule fixture).

## Risks / Trade-offs

- Contract spans three roles — mitigated: the orchestration molecule suite is the end-to-end gate
  (cert issuance + joins + Ready + reconverge), and the companion changes mirror the same
  requirements per host role.
- Per-link binding depends on NetworkManager managing the link; `*_dns_per_link: false` +
  `systemd.network` is the documented escape hatch for networkd-managed fleets (out of scope to
  implement here).

## Addendum — cert-request validation path (2026-12-17 forensics)

`ipa cert-request` runs two independent validations over the CSR's IP SANs; each killed the
converge for a different reason, and the DNS tasks in `tasks/certs/ipa-kubernetes-ca.yml` are
load-bearing for both:

1. **FreeIPA layer** (`cert.py::_validate_san_ips`): for each IP SAN, the PTR values come from
   `ipa dnsrecord-show` (API), but the zone walk (`zone_for_name`) and the forward reachability
   resolution run through **idm's system resolver** — hence the service-CIDR reverse zone must be
   a route domain on idm's link (task 2.5), and PTR values must be FQDNs with trailing dots
   (task 2.4) or named renders them relative to the reverse zone and the round-trip fails.
   Every SAN DNS name outside the principal must also be covered by `ipahost`/`ipaservice`
   entries — the `HTTP/kubernetes-svc` + `HTTP/kubernetes-master` service principals created in
   `ipa-api-server.yml` satisfy this for the SAN aliases (no `ipahost` alias entries needed).
2. **Dogtag layer**: reachability validation is disabled via the profile flag
   (`disableDogtagReachabilityValidation=true`), which does NOT relax (1) — do not read the
   profile flag as a bypass of the FreeIPA-layer check.

## Addendum — DNS wiring ownership (post-cold-cycle cleanup, 2026-12-17)

The service-reverse-zone value (and any future scenario-scoped DNS wiring) lives exactly once
per delivery plane; no copies at consumption sites:

- **Role defaults** hold only the canonical derivation (`kube_dns_service_reverse_zone`) —
  consumed by `ipa-kubernetes-ca.yml` (zone name, PTR zone name) and by the
  `orchestration_kube_dns_ip` derivation. The `*_dns_extra_domains` keys were removed from
  defaults: this role never includes freeipa_server/securehost, so they could never be in scope
  here — they only ever created the illusion of an ownership that inventory was actually
  providing.
- **Molecule scenarios** deliver through ONE `molecule/_shared/group_vars/all.yml` linked from
  each scenario's `molecule.yml` via `provisioner.inventory.links: {group_vars:
  ../_shared/group_vars}` — molecule links it into the ephemeral inventory for both the prepare
  and converge plays; self-documenting, no git symlinks. `molecule/_shared/` is inert as a
  scenario (no `molecule.yml` inside).
- **Production** delivers through `inventories/configure-vms/group_vars/all/vars.yml`.

Precedence trap (why the link targets `_shared`, never `defaults`): group_vars outrank role
defaults, so pointing `links.group_vars` at `defaults/main.yml` would promote EVERY role default
to group_vars precedence and silently shadow scenario/include_role overrides. The shared file
must carry only the scenario-scoped keys.
