# Proposal

## Why

Exposing `kube-apiserver` behind an external L7 TLS-terminating reverse proxy under a consumer-facing public domain (e.g. `https://platform.osgiliath.net`) is currently blocked by four internal PKI and lifecycle defects in `tcharl.ansible_orchestration`: `apiserver.crt` and `kubeadm.crt` are written as leaf-only PEMs without their FreeIPA lightweight sub-CA intermediates (breaking RFC 8446 chain validation against `/etc/ipa/ca.crt`), `ipa-front-proxy.yml` half-migrated `front-proxy-client.crt` to CA #2 (`CN=<master>`) while leaving `kube-apiserver` anchored to kubeadm's self-signed `front-proxy-ca.crt` and `--requestheader-allowed-names=front-proxy-client`, `kube-system/kubeadm-config` drifts from the patched static-pod manifests, and the role provides no first-class consumer contract (`kube_public_hostname`) for public API SANs, service-scoped front-proxy trust, or an external consumer kubeconfig.

## What Changes

- **First-class public endpoint identity (`kube_public_hostname`, `kube_public_tls_externally_managed`)**: Add opt-in defaults (`kube_public_hostname: ""`, `kube_public_tls_externally_managed: true`) with zero reverse-proxy coupling. When `kube_public_hostname` is set, the role provisions `HTTP/<kube_public_hostname>` (for `apiserver.crt` `DNS:<kube_public_hostname>` SAN) and `HTTPS/<kube_public_hostname>` (authorized on the front-proxy CA ACL and added to `--requestheader-allowed-names=front-proxy-client,<kube_public_hostname>`), and renders a portable consumer kubeconfig at `/home/kubecreds/<kube_public_hostname>.kubeconfig` (`0600`).
- **Dedicated FreeIPA Front-Proxy Sub-CA (`kubernetes-front-proxy-ca`, CA #3)**: Provision lightweight sub-CA `kubernetes-front-proxy-ca` with a strictly principal-scoped CA ACL (`kubernetes-front-proxy-ca-acl` — no `--usercat=all` and no `--servicecat=all`, granting only `host/<master>` for static-subject profile `kubeFrontProxy` (`CN=front-proxy-client`) and, when set, service `HTTPS/<kube_public_hostname>` for `caIPAserviceCert`). Install CA #3 to `/etc/kubernetes/pki/front-proxy-ca.crt` and retire kubeadm's `/etc/kubernetes/pki/front-proxy-ca.key`.
- **RFC 8446 Fullchain Certificates & In-Place Live-Cluster Upgrade**: Assemble `apiserver.crt` (`leaf + kubernetes-ca`) and `kubeadm.crt` (`leaf + kubeclusteradm`) as 2-certificate fullchain PEMs at issuance and during unattended renewal. Extend `_cert_swap_decision.yml` with required-SANs and chain-completeness checks so adding `kube_public_hostname` or upgrading an existing single-leaf cluster repairs `apiserver.crt` and `kubeadm.crt` in-place without `reset_kube: true`.
- **`kube_alt_names` SAN Principal & Renewal Parity**: Register `HTTP/<san>` `ipaservice` principals for all `kube_alt_names` entries and preserve `kube_public_hostname` + `kube_alt_names` across `kube-cert-renew.sh.j2`.
- **`kubeadm-config` ConfigMap Trust Synchronization**: Reconcile `ClusterConfiguration` (`apiServer.extraArgs` and `controllerManager.extraArgs`) in `kube-system/kubeadm-config` with the post-swap static-pod flags so future `kubeadm upgrade` runs never resurrect retired kubeadm CA references.

## Capabilities

### New Capabilities
- `public-api-endpoint`: Consumer-facing public Kubernetes API identity (`kube_public_hostname` and external TLS trust mode) governing public API server SANs, service-principal-scoped front-proxy authorization (`HTTPS/<kube_public_hostname>`), and portable external consumer kubeconfig generation and renewal.

### Modified Capabilities
- `ipa-pki-bootstrap`: Adds CA #3 (`kubernetes-front-proxy-ca`) replacing `front-proxy-ca.crt` and retiring `front-proxy-ca.key`, moves `front-proxy-client.crt` to CA #3 (`kubeFrontProxy`, `CN=front-proxy-client`), requires fullchain (`leaf + sub-CA`) `apiserver.crt` with required-SAN drift detection and `kube_alt_names` `ipaservice` creation, and synchronizes `kube-system/kubeadm-config`.
- `ipa-kubectl-auth`: Requires `kubeadm.crt` to contain the fullchain PEM (`leaf + kubeclusteradm` CA #2) with in-place upgrade of legacy leaf-only files.
- `kube-cert-renewal`: Updates unattended renewal to re-issue `front-proxy-client.crt` from `kubernetes-front-proxy-ca` (`kubeFrontProxy`), preserve fullchain PEMs and `kube_public_hostname`/`kube_alt_names` SANs, and refresh `/home/kubecreds/<kube_public_hostname>.kubeconfig` on admin cert renewal.

## Impact

- **Role files**: `defaults/main.yml`, `tasks/certs/_cert_swap_decision.yml`, `tasks/certs/ipa-certs.yml`, `tasks/certs/ipa-api-server.yml`, `tasks/certs/ipa-front-proxy.yml`, `tasks/certs/ipa-front-proxy-ca.yml` (new), `tasks/certs/_ipa-ca-acl-grants.yml`, `tasks/certs/ipa-pki-swap.yml`, `tasks/admin-user.yml`, `tasks/external-kubeconfig.yml` (new), `tasks/delete-ipa-cleanup.yml`, `templates/kube-cert-renew.sh.j2`, `templates/external-kubeconfig.conf.j2` (new).
- **Tests**: `molecule/default/tests/test_master.py` (CA #3 front-proxy assertions, fullchain verification against `/etc/ipa/ca.crt`, `kubeadm-config` drift check, and public-endpoint kubeconfig/SAN coverage).
- **Backward compatibility**: Fully additive. With `kube_public_hostname: ""` (default), standalone cluster behavior is unchanged while fixing the broken front-proxy CA, incomplete TLS chains, and `kubeadm-config` drift.
