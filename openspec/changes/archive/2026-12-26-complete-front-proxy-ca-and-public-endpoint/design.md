# Design

## Context

See `proposal.md` — Why. Current implementation facts in `tcharl.ansible_orchestration`:

- **Two-CA state today**: `CA #1` (`kubernetes-ca`) signs `apiserver.crt` and serves as `/etc/kubernetes/pki/ca.crt`; `CA #2` (`kubeclusteradm`) signs `kubeadm.crt`, `node-client.crt`, `apiserver-kubelet-client.crt`, `controller-manager-client.crt`, `scheduler-client.crt`, and `front-proxy-client.crt`.
- **Broken front-proxy plane**: `tasks/certs/ipa-front-proxy.yml` enrolls `front-proxy-client.crt` under `CA #2` (`kubeAdministrators` profile -> `CN=<master_fqdn>, O=system:masters`), while `/etc/kubernetes/manifests/kube-apiserver.yaml` still carries kubeadm's untouched `--requestheader-client-ca-file=/etc/kubernetes/pki/front-proxy-ca.crt` (self-signed kubeadm CA, `front-proxy-ca.key` still on disk) and `--requestheader-allowed-names=front-proxy-client`.
- **Leaf-only PEM outputs**: `freeipa.ansible_freeipa.ipacert` writes only the leaf certificate. Unlike Go's `crypto/x509` (which trusts intermediate CAs directly when loaded into a pool), OpenSSL verifiers (such as NGINX `proxy_ssl_verify` or `ssl_verify_client` anchored to `/etc/ipa/ca.crt`) require the peer to present `[leaf + intermediate sub-CA]` per RFC 8446 §4.4.2.
- **`_cert_swap_decision.yml` limitation**: evaluates only file existence, issuer substring, and `notAfter` threshold — it cannot detect missing DNS SANs (when `kube_public_hostname` is added to an existing cluster) or single-leaf files lacking their intermediate sub-CA.
- **Monorepo hygiene (`roles/AGENTS.md`)**: native modules over shell where available, shared Kerberos ticketing exclusively through `tasks/_krb_ticket.yml` (`/run/krb5cc`), privileged admin tickets delegated only to `idm`, zero reverse-proxy/NGINX coupling inside `tcharl.ansible_orchestration`.

## Goals / Non-Goals

**Goals:**
- Complete the FreeIPA single-signer trust model by migrating the Kubernetes front-proxy trust plane onto a third dedicated FreeIPA lightweight sub-CA (`kubernetes-front-proxy-ca`) with strict principal-level ACL isolation.
- Emit RFC 8446 fullchain PEMs (`leaf + sub-CA`) for `apiserver.crt` and `kubeadm.crt` across fresh installs, non-destructive live-cluster upgrades, and unattended timer renewals.
- Provide a clean, proxy-agnostic consumer contract (`kube_public_hostname`, `kube_public_tls_externally_managed`) using logical service principals (`HTTP/<public_hostname>`, `HTTPS/<public_hostname>`) so no physical proxy hostname ever leaks into cluster configuration.
- Eliminate `kubeadm-config` ConfigMap drift for all swapped PKI flags.

**Non-Goals:**
- Zero NGINX, Docker, or `tcharl.reverse_proxy` tasks or variables in this role.
- No migration of the isolated local `etcd` CA (`/etc/kubernetes/pki/etcd/ca.{crt,key}`).
- No change to internal `/etc/kubernetes/admin.conf` targeting (`https://<master_fqdn>:<port>` stays internal so control-plane operations never depend on external DNS or a reverse proxy).

## Decisions

### D1 — Dedicated CA #3 (`kubernetes-front-proxy-ca`) with zero-wildcard CA ACL
Reusing `CA #2` (`kubeclusteradm`) for `--requestheader-client-ca-file` would place worker nodes and user certs in the same cryptographic trust domain as authenticating proxies (relying solely on `--requestheader-allowed-names` string matching to prevent arbitrary user impersonation). Furthermore, `tasks/certs/ipa-ca-ensure.yml` creates CA ACLs with `--usercat=all --servicecat=all`, which on a front-proxy CA would allow any realm user to mint an impersonation-capable certificate.

Instead, `tasks/certs/ipa-front-proxy-ca.yml` creates:
- Lightweight CA `kubernetes-front-proxy-ca` (`CN=kubernetes-front-proxy-ca,O=<REALM>`).
- Static-subject profile `kubeFrontProxy` (`CN=front-proxy-client, O=system:kube-front-proxy`, via `ipa-ca-profile.yml`).
- Restricted CA ACL `kubernetes-front-proxy-ca-acl` created with **neither** `--usercat=all` nor `--servicecat=all`:
  - Profile `kubeFrontProxy` + explicit host grant `--hosts=<master_fqdn>` (authorizes master's `host/<master_fqdn>` keytab to enroll/renew `front-proxy-client.crt`).
  - When `kube_public_hostname` is non-empty: profile `caIPAserviceCert` + explicit service grant `--services=HTTPS/<kube_public_hostname>` (authorizes only the logical public endpoint's service keytab to enroll/renew `CN=<kube_public_hostname>`).

`/etc/kubernetes/pki/front-proxy-ca.crt` is replaced in-place with `kubernetes-front-proxy-ca`'s certificate (fetched via the existing drift-gated `ca_download` shuttle in `ipa-certs.yml`), and `/etc/kubernetes/pki/front-proxy-ca.key` is deleted in `ipa-pki-swap.yml`.

### D2 — Public endpoint identity via `HTTP/<public>` and `HTTPS/<public>` service principals
When `kube_public_hostname` (e.g. `platform.osgiliath.net`) is non-empty:
1. `ipa-api-server.yml` ensures `HTTP/{{ kube_public_hostname }}` (`host: "{{ orchestration_host_hostname }}"`, `skip_host_check: true`, `force: true` — plus every entry in `kube_alt_names`), allowing `master`'s host keytab to self-enroll and renew `apiserver.crt` carrying `DNS:{{ kube_public_hostname }}`.
2. `ipa-front-proxy-ca.yml` ensures `HTTPS/{{ kube_public_hostname }}` (`skip_host_check: true`, `force: true`) so an external reverse proxy can export that service's keytab and authenticate to `kube-apiserver` as `CN={{ kube_public_hostname }}`.
3. `ipa-certs.yml` reconciles `--requestheader-allowed-names` in `/etc/kubernetes/manifests/kube-apiserver.yaml` to `front-proxy-client,{{ kube_public_hostname }}` (or `front-proxy-client` when empty).

Alternative considered: `kube_front_proxy_extra_hosts: ["rpi3.internal..."]` — rejected because it leaks internal proxy machine hostnames into consumer cluster config and couples control-plane PKI to physical proxy hardware.

### D3 — Fullchain assembly (`leaf + sub-CA`) and SAN-aware `_cert_swap_decision.yml`
- `_cert_swap_decision.yml` gains optional `cert_swap_required_sans: []`: when any required `DNS:<name>` is absent from `openssl x509 -in "$CERT" -noout -ext subjectAltName`, it emits `MISSING-SAN` and triggers re-issuance.
- `ipa-api-server.yml` writes the `ipacert` output to `apiserver.leaf.crt` (or stages and combines) and writes `apiserver.crt` = `leaf + ca.crt` (`kubernetes-ca`) via `slurp` + `copy: content:` (shuttled bytes exemption per `roles/AGENTS.md`). Even when `apiserver_swap_needed` is `false`, if `apiserver.crt` contains only 1 certificate block, the combine task upgrades it to 2 certificates and touches `kube-apiserver.yaml`.
- `admin-user.yml` applies the symmetric pattern for `/home/kubecreds/kubeadm.crt` = `leaf + ca.crt.kubeclusteradm`, upgrading an existing 1-cert `kubeadm.crt` in-place without regenerating `kubeadm.pem`.
- `templates/kube-cert-renew.sh.j2` appends `$PKI_DIR/ca.crt` when renewing `apiserver.crt` and `$PKI_DIR/ca.crt.kubeclusteradm` when renewing `kubeadm.crt`, and carries `DNS:{{ kube_public_hostname }}` + `kube_alt_names` in the apiserver renewal CSR.

### D4 — Portable consumer kubeconfig (`{{ kube_credential_folder }}/{{ kube_public_hostname }}.kubeconfig`)
`tasks/external-kubeconfig.yml` (run after `admin-user.yml` when `kube_public_hostname | length > 0`) templates `{{ kube_credential_folder }}/{{ kube_public_hostname }}.kubeconfig` (`0600` root:root):
- `server: https://{{ kube_public_hostname }}` (standard port 443).
- `client-certificate-data`: base64 of fullchain `kubeadm.crt`; `client-key-data`: base64 of `kubeadm.pem`.
- When `kube_public_tls_externally_managed | bool` is `true` (ACME / Let's Encrypt on reverse proxy): omits `certificate-authority-data` so clients validate against OS system roots.
- When `false` (IdM-issued frontend cert in Molecule / internal LAN): embeds `ca.crt + /etc/ipa/ca.crt` as `certificate-authority-data`.
- `kube-cert-renew.sh.j2` regenerates this file whenever `kubeadm.crt` is renewed.

### D5 — `kubeadm-config` ConfigMap reconciliation
In `tasks/certs/ipa-pki-swap.yml` (after the API healthz/lease/scheduler gates pass), read `kube-system/kubeadm-config` via `kubernetes.core.k8s_info`, parse `data.ClusterConfiguration` (`from_yaml`), merge the post-swap `apiServer.extraArgs` (`client-ca-file: /etc/kubernetes/pki/ca-bundle.crt`, `requestheader-client-ca-file: /etc/kubernetes/pki/front-proxy-ca.crt`, `requestheader-allowed-names: ...`) and `controllerManager.extraArgs` (`root-ca-file: /etc/kubernetes/pki/ca-bundle.crt`, `client-ca-file: /etc/kubernetes/pki/ca-bundle.crt`, `cluster-signing-cert-file: ""`, `cluster-signing-key-file: ""`), and patch the ConfigMap via `kubernetes.core.k8s` only when the normalized dict differs (idempotent on reconverge). Note: `kubeadm` v1beta4 `extraArgs` uses list-of-`{name, value}` objects (observed in `tasks/kube-install.yml:171-173`), while v1beta3 uses a map; the merge selects the representation from `ClusterConfiguration.apiVersion` and repairs drifted shapes.

## Risks / Trade-offs

- [`openssl x509` reads only the first PEM block of a fullchain file] → Putting `leaf` first and `sub-CA` second (standard RFC 8446 order) keeps every existing `openssl x509 -in apiserver.crt` / `kubeadm.crt` inspection, serial extraction (`delete-ipa-cleanup.yml`), and `x509_certificate_info` task reading the leaf transparently.
- [`kubeadm-config` `extraArgs` schema differs between kubeadm `v1beta3` (dict) and `v1beta4` (list of `{name, value}`)] → Select the representation from `ClusterConfiguration.apiVersion` before merging so K8s `1.36` (`v1beta4`) list format is enforced and any drifted map is repaired.
- [Live cluster re-converge restarts `kube-apiserver` once when upgrading `apiserver.crt` to fullchain + new SAN] → Handled by the existing validated `/healthz` readiness gate immediately after the static-pod manifest touch in `ipa-certs.yml`.

## Migration Plan

1. Non-destructive converge (`reset_kube: false`) on an existing cluster upgrades `front-proxy-ca.crt` -> CA #3, retires `front-proxy-ca.key`, re-issues `front-proxy-client.crt` (`CN=front-proxy-client`), upgrades `apiserver.crt` (adding `DNS:<kube_public_hostname>` + fullchain) and `kubeadm.crt` (fullchain), reconciles `kubeadm-config`, and writes `/home/kubecreds/<kube_public_hostname>.kubeconfig`.
2. Verification gate: full Molecule cycle (`destroy -> converge-monorepo -> verify-monorepo` + reconverge idempotence) on `parallels` (macOS).
