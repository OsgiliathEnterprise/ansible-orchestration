# Tasks

## 1. Join block hardening

- [x] 1.1 Commit/keep the defensive guard on the node-registration gate in
      `tasks/kube-install-join-node.yml`:
      `until: node_check.resources | default([]) | length > 0` (budget and rescue path unchanged).
- [x] 1.2 Audit every API endpoint in the join block (`kube-install-join-node.yml`, healthz gates)
      for hardcoded port; all must render `orchestration_kube_port`.
      (Audited: the only join-block endpoint, `…/healthz`, renders `orchestration_kube_port`;
      no literal `:6443` remains in the join flow.)

## 2. DNS contract alignment (spec + tests — role code lives in companion changes)

- [x] 2.1 Rewrite this role's `resolved-dns-scoping` delta from the superseded global
      route-only-domains premise to the single-responder model (per-link exclusive binding to
      the IPA server, `Domains=`-free fallback-only drop-in), as ADDED requirements with the
      IP-SAN dependency and the topology-portability requirement.
- [x] 2.2 Drop the descoped locale requirement from the `kube-node-join` delta (context kept in
      proposal/design only).
- [x] 2.3 Verify molecule assertions match the contract end-to-end (no assertion anywhere in
      `molecule/*/tests/` may expect a global `Domains=` or the IPA IP as a global server;
      per-host binding assertions live in the companion role suites).
- [x] 2.4 `tasks/certs/ipa-kubernetes-ca.yml`: trailing dot on the created PTR values
      (`kubernetes-svc.<domain>.`, `kubernetes-master.<domain>.`). Undotted values are stored
      as-is and named renders them relative to the reverse zone
      (`kubernetes-svc.osgiliath.test.0.96.10.in-addr.arpa.`), breaking the dig-PTR round-trip
      on the system-resolver path of `_validate_san_ips`. Live-proven (cert issued with all
      three DNS SANs + both IP SANs).
- [x] 2.5 Provision the kubernetes service-CIDR reverse zone into the per-link DNS bindings:
      `_validate_san_ips` (`_ip_ptr_records`/`zone_for_name`) walks the zone's SOA/PTR through
      idm's SYSTEM resolver, so it must be a route domain on idm's link — unrouted it falls to
      the public fallback → "IP address in subjectAltName ... does not have PTR record".
      Delivered via `defaults/main.yml` (`kube_dns_service_reverse_zone` + the two
      `*_dns_extra_domains` handoffs; clients, play-scoped) and `molecule/*/group_vars/all.yml`
      + production `group_vars/all/vars.yml` (idm is only a delegate target here, so the role
      defaults cannot reach the prepare-play/inventory plays that bind its link). Live-proven
      idm-side (routing the zone made the cert request pass); end-to-end through these variables
      is proven by the 3.1 cold cycle. (Molecule wiring since consolidated — see section 4.)

## 3. Validation gate

- [x] 3.1 Full cycle on the host-OS-matched scenario (macOS→`parallels`, Linux→`kvm`):
      `destroy → converge-monorepo → verify-monorepo`, green (all nodes Ready, per-pod evidence,
      PV mounts). (Proven cold: 77/77 verify, IPA-signed cert chain tests included, zero manual
      patches — role truth only. Cold prepare also proved the client-side bindings: all kube
      hosts + idm carry dns=idm-ip with the three route domains `~<company_domain>`,
      `~<host-reverse>`, `~0.96.10.in-addr.arpa`, and idm's profile keeps `connection.zone=internal`.)
- [x] 3.2 Steady-state reconverge (`-e reset_kube=false`) all-changed=0, zero resolved restarts —
      proves the companion roles' content gates from the integration side. (Proven on the
      parallels warm topology: ok=330/85/85, changed=0 on all hosts. Required fixing the
      resolved-restart gate in `kube-install.yml`: expected-IPA-DNS now derives from
      `orchestration_idm_ip` (facts.yml, delegated idm NIC facts — never `hostvars[].ansible_host`,
      which is 127.0.0.1 under port-forwarded molecule inventories) and is `trim`-ed, because a
      trailing-whitespace folded scalar made the regex match fail and restart resolved every run.)

## 4. DNS wiring cleanup (post-cold-cycle review, 2026-12-17)

- [x] 4.1 Molecule inventory consolidation: add `molecule/_shared/group_vars/all.yml` carrying
      ONLY `freeipa_server_dns_extra_domains` / `securehost_dns_extra_domains` (the five scenario
      copies are byte-identical, DNS-block-only — verified), declare
      `provisioner.inventory.links: {group_vars: ../_shared/group_vars}` in all five scenarios'
      `molecule.yml` (molecule links it natively into the ephemeral inventory for both prepare
      and converge; self-documenting, no git symlinks), then delete the five scenario
      `group_vars/all.yml` copies. Precedence trap: never point `links.group_vars` at
      `defaults/main.yml` — group_vars outrank role defaults, which would silently promote every
      role default above `include_role`/scenario values.
- [x] 4.2 `defaults/main.yml`: remove the dead `freeipa_server_dns_extra_domains` /
      `securehost_dns_extra_domains` keys (zero consumers in `tasks/` `templates/` `handlers/`;
      this role never includes those two roles, so the handoffs can only ever be dead here) —
      keep `kube_dns_service_reverse_zone` as the single canonical derivation.
- [x] 4.3 `tasks/certs/ipa-kubernetes-ca.yml`: consume `kube_dns_service_reverse_zone` for the
      `ipadnszone` `name` and the `ipadnsrecord` `zone_name` instead of re-inlining the
      `next_nth_usable(1)` chain at both sites; the PTR `name` keeps its own last-octet
      derivation (different value — the record label, not the zone).
- [x] 4.4 `defaults/main.yml`: derive `orchestration_kube_dns_ip` as
      `{{ (kube_service_cidr | default('10.96.0.0/12')) | ansible.utils.next_nth_usable(10) }}`
      — the 10th usable address, matching kubeadm's CoreDNS ClusterIP convention; evaluates to
      the same `10.96.0.10` for the default (verified) and now follows `kube_service_cidr`
      overrides instead of silently drifting from them (sole consumer:
      `templates/kubelet-config.yaml.j2` clusterDNS).
- [x] 4.5 Validation: cold cycle on the host-OS-matched scenario (the inventory link is only
      exercised through prepare) + `-e reset_kube=false` reconverge for all-changed=0. The other
      scenarios receive the molecule.yml edit but are host-OS-gated — machine-verified on
      `parallels` only. (Proven: cold prepare consumed the linked `group_vars/all.yml` — all
      four hosts bound to the IDM resolver with all three route domains, role-only state;
      converge ok=498/161x2, verify **77/77** green; reconverge `-e reset_kube=false`
      **changed=0 on all hosts** (ok=326/83/83), zero resolved restarts, no re-joins. VMs
      destroyed after green.)
- [x] 4.6 `tasks/kube-install.yml` resolved-restart gate: `regex_escape` the IP before it enters
      the `select('search', ...)` match on `kube_expected_dns_ip` — unescaped dots are regex
      wildcards, so the gate can silently accept a foreign address (skipping a needed restart)
      or reject a correct one. Latent false-positive class, no behavior change today; the `trim`
      already in place stays.
