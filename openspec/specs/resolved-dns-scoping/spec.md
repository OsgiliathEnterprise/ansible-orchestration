# Resolved DNS Scoping

## Purpose

Defines how systemd-resolved is configured on IPA infrastructure hosts under the single-responder
model: the IPA DNS (bind) server is the only responder for the private namespaces, reached through
per-link NetworkManager bindings, while a public fallback resolver answers everything else. Since
`resolved.conf.d` drop-ins assign routing domains to every global server, drop-ins carry no
`Domains=` and the private namespaces are never routed to the public resolver.

## Requirements


### Requirement: Single responder per namespace on every orchestrated host

Every host in an orchestrated deployment SHALL present a disjoint DNS authority split:
the IPA DNS (bind) server is the **only** responder for the private namespaces (company domain +
declared private reverse zone), and the public fallback resolver (default `8.8.8.8`,
overridable per role via `freeipa_server_dns_fallback` / `securehost_dns_fallback`) is the
responder for everything else. Both SHALL always be configured — neither evicted in favor of the
other.

Because `resolved.conf.d` drop-ins assign routing domains to **every** global server and resolved
treats a public resolver's NXDOMAIN as a valid winning answer (parallel query, no failover,
negative-cached), a drop-in `Domains=` line naming the private namespaces is **forbidden**, and so
is listing the IPA server in the global `DNS=` set. Scoping is therefore achieved exclusively
through **per-link** configuration: the managed NetworkManager connection carries the IPA server
IP in `ipv4.dns` and the `~`-scoped private zones in `ipv4.dns-search` (with
`ipv4.ignore-auto-dns` enabled), persisted in the connection profile.

#### Scenario: Server host resolved state after converge

- **WHEN** the IPA server role has converged on the idm host
- **THEN** `resolvectl status` shows the bind IP on the link whose domain list carries the
  route-only entries `~<company_domain>` and `~<reversed-zone>.in-addr.arpa`
- **AND** the public fallback appears as a global server with **no** routing domain for the
  private namespaces

#### Scenario: Client host resolved state after converge

- **WHEN** the securehost role has converged on an IPA client host
- **THEN** the client shows the same binding pattern as the server host, with the IPA server IP
  bound on the link to the private zones

#### Scenario: Publicly registered company domain does not shadow internals

- **WHEN** the company domain is a real publicly registered domain and a configured host resolves
  an internal-only name under it
- **THEN** resolution returns the IPA server's answer, never the public resolver's NXDOMAIN

#### Scenario: Public resolution keeps working

- **WHEN** any configured host resolves a name outside the private namespaces
- **THEN** the query is answered through the public fallback resolver

### Requirement: Certificate IP-SAN validation depends only on the scoped private path

Issuance of IPA-signed certificates carrying IP SANs (API server, kubelet, front-proxy) SHALL
succeed with only the contract above configured: IPA's `_validate_san_ips` zone discovery for each
IP SAN SHALL be answered by the IPA server (forward and reverse zones of the private namespace
bound to it on the link), never shadowed by the public resolver. No task may paper over
resolution failures by widening SAN lists or relaxing `verify_host_resolvable`.

#### Scenario: API server cert issues on a clean host

- **WHEN** a freshly converged host (drop-in fallback-only, link bound per contract) requests the
  API server certificate
- **THEN** `_validate_san_ips` resolves the zone SOA and the reverse zone via the IPA server and
  enrollment succeeds

### Requirement: DNS scoping is topology-portable across the stack

No NIC name, connection profile name, or private-network literal SHALL be hard-coded in any
orchestration-path role. The binding SHALL be derived from inventory-level facts —
`preferred_nic` (falling back to the default-route interface), the exposed-IP facts, and the
per-role reverse-network variables defaulting to the /24 of the actual address
(`freeipa_server_idm_dns_cidr`, `securehost_idm_dns_cidr`) — so any topology (different hardware,
NIC naming such as `ens3`/`bridge_enp5s0`, non-`10/8` subnets) converges **without
DNS-specific configuration**. Where a default cannot serve, each derivation SHALL be explicitly
specifiable per inventory/host_vars: `freeipa_server_dns_connection` /
`securehost_dns_connection`, `*_dns_fallback`, `*_dns_per_link`.

#### Scenario: Heterogeneous fleet converges transparently

- **WHEN** the orchestration playbook converges a fleet whose hosts use different NIC names and
  sit on different /24s, with only `company_domain`, `preferred_nic` where non-default, and the
  inventory topology declared
- **THEN** every host ends with its own bind/IPA server bound on its own connection with its own
  reverse zone, with no host-specific DNS variables beyond the topology itself

#### Scenario: Escape hatches honored

- **WHEN** an inventory overrides `securehost_dns_connection` (or the server-side twin) and
  `*_dns_fallback`
- **THEN** the binding lands on the named profile and the drop-in carries the named fallback(s),
  with the no-`Domains=` invariant preserved

### Requirement: Public resolution keeps its fallback
Queries outside the private namespaces SHALL fall through to the public resolver as the second-listed global server. Internet name resolution and public IP reverse lookups MUST NOT be affected by the route-only domain entries.

#### Scenario: Public hostname resolves via fallback
- **WHEN** a configured host resolves a public hostname (e.g., `example.com`)
- **THEN** the query is answered through the public resolver

#### Scenario: Public IP reverse lookup uses fallback
- **WHEN** a configured host performs a reverse lookup for an IP outside all declared private networks
- **THEN** the query goes to the public resolver, not bind

### Requirement: Configuration is idempotent and restart-gated
The resolved drop-in SHALL be deployed by the infrastructure roles during prepare (server role on the idm host, client role on clients) with content stable across re-runs. systemd-resolved SHALL only be restarted when the file content actually changed.

#### Scenario: Re-run without changes triggers no restart
- **WHEN** the role runs a second time and the rendered drop-in is unchanged
- **THEN** no resolved restart is triggered

#### Scenario: Variable change updates config once
- **WHEN** the CIDR variable or company domain changes between runs
- **THEN** the drop-in file is updated and systemd-resolved is restarted exactly once for that change
