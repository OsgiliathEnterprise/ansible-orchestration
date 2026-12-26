# Tasks

## 1. Defaults and Front-Proxy Sub-CA (CA #3) Bootstrap

- [x] 1.1 Add `ipa_front_proxy_ca_name: "kubernetes-front-proxy-ca"`, `kube_public_hostname: ""`, and `kube_public_tls_externally_managed: true` to `defaults/main.yml`, and verify `ansible-lint` passes on `defaults/main.yml`.
- [x] 1.2 Create `tasks/certs/ipa-front-proxy-ca.yml` to provision FreeIPA lightweight CA `kubernetes-front-proxy-ca`, static-subject profile `kubeFrontProxy` (`CN=front-proxy-client, O=system:kube-front-proxy`), and restricted `kubernetes-front-proxy-ca-acl` (no `usercat=all` or `servicecat=all`, granting `host/<master>` and, when `kube_public_hostname` is set, service `HTTPS/<kube_public_hostname>` with `caIPAserviceCert`), and verify via testinfra in `molecule/default/tests/test_master.py` that the CA, profile, and least-privilege ACL exist on FreeIPA.
- [x] 1.3 Wire `ipa-front-proxy-ca.yml` into `tasks/certs/ipa-certs.yml` (drift-gated CA #3 fetch installing `/etc/kubernetes/pki/front-proxy-ca.crt` and `--requestheader-allowed-names` reconciliation), `tasks/certs/_ipa-ca-acl-grants.yml` / `tasks/certs/ipa-cert-renewal.yml` (steady-state ACL re-assert), `tasks/certs/ipa-pki-swap.yml` (retire `/etc/kubernetes/pki/front-proxy-ca.key`), and `tasks/delete-ipa-cleanup.yml` (revoke front-proxy cert from CA #3 while preserving CA #3, its ACL, and `kubeFrontProxy` on `reset_kube`), and verify `test_master.py` asserts `front-proxy-ca.key` absence and CA #3 issuer on `front-proxy-client.crt`.
- [x] 1.4 Update `tasks/certs/ipa-front-proxy.yml` to enroll `/etc/kubernetes/pki/front-proxy-client.crt` against `{{ ipa_front_proxy_ca_name }}` using profile `kubeFrontProxy`, and verify `openssl verify -CAfile /etc/kubernetes/pki/front-proxy-ca.crt /etc/kubernetes/pki/front-proxy-client.crt` and `CN=front-proxy-client` in `test_master.py`.

## 2. RFC 8446 Fullchain Certificates, Public SANs, and Live-Upgrade Gate

- [x] 2.1 Extend `tasks/certs/_cert_swap_decision.yml` with `cert_swap_required_sans` so missing DNS SANs trigger re-issuance even when the existing leaf is valid, and verify with a testinfra check covering required SAN presence on `apiserver.crt`.
- [x] 2.2 Update `tasks/certs/ipa-api-server.yml` to ensure `HTTP/<san>` `ipaservice` principals for `kube_public_hostname` (when non-empty) and all `kube_alt_names`, include `DNS:<kube_public_hostname>` in the CSR, assemble `/etc/kubernetes/pki/apiserver.crt` as `leaf + ca.crt` fullchain, and upgrade any single-leaf `apiserver.crt` in-place (touching `kube-apiserver.yaml` when upgraded), and verify in `test_master.py` that `openssl s_client -connect <master>:<port>` validates against `/etc/ipa/ca.crt` alone.
- [x] 2.3 Update `tasks/admin-user.yml` to assemble `/home/kubecreds/kubeadm.crt` as `leaf + ca.crt.kubeclusteradm` fullchain and upgrade any single-leaf `kubeadm.crt` in-place without regenerating `kubeadm.pem`, and verify in `test_master.py` that `/home/kubecreds/kubeadm.crt` contains 2 certificates chaining to `/etc/ipa/ca.crt`.

## 3. Portable External Consumer Kubeconfig, Renewal Parity, and ConfigMap Sync

- [x] 3.1 Create `templates/external-kubeconfig.conf.j2` and `tasks/external-kubeconfig.yml` (included from `tasks/main.yml` after `admin-user.yml` when `kube_public_hostname | length > 0`) writing `0600` `{{ kube_credential_folder }}/{{ kube_public_hostname }}.kubeconfig` (`server: https://{{ kube_public_hostname }}`, embedded fullchain admin cert/key, conditional CA data per `kube_public_tls_externally_managed`), and verify mode, server URL, and embedded credentials in `test_master.py`.
- [x] 3.2 Update `templates/kube-cert-renew.sh.j2` to renew `front-proxy-client.crt` from `{{ ipa_front_proxy_ca_name }}` (`kubeFrontProxy`), preserve 2-certificate fullchains on `apiserver.crt` and `kubeadm.crt`, retain `DNS:{{ kube_public_hostname }}` and `kube_alt_names` SANs on `apiserver.crt`, and refresh `{{ kube_credential_folder }}/{{ kube_public_hostname }}.kubeconfig` when `kubeadm.crt` renews, and verify forced-eligibility renewal preserves fullchains and no-op ticks report zero churn in `test_master.py`.
- [x] 3.3 Add `kube-system/kubeadm-config` `ClusterConfiguration` reconciliation in `tasks/certs/ipa-pki-swap.yml` (handling kubeadm `v1beta4` list-form `extraArgs` idempotently), update `AGENTS.md` L3 task-flow diagram for the new task files, and verify in `test_master.py` that `kubeadm-config` `extraArgs` match the on-disk static-pod manifest flags.

## 4. End-to-End Molecule Gate

- [x] 4.1 Run the full host-OS-matched Molecule verification cycle (`destroy -> converge-monorepo -> verify-monorepo` plus a second `converge-monorepo` for steady-state idempotence and final `destroy` on `--scenario-name=parallels`) and verify all tests pass with zero steady-state drift.

## Workflow follow-up

- Archive the change once implementation and Molecule verification are green.
