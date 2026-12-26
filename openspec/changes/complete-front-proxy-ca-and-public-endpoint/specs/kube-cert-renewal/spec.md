# Spec Delta

## ADDED Requirements

### Requirement: Renewal re-issues front-proxy certificate from CA #3
When `/etc/kubernetes/pki/front-proxy-client.crt` becomes eligible for renewal on the master, the renewal script SHALL re-issue it from `kubernetes-front-proxy-ca` (CA #3) using static-subject profile `kubeFrontProxy` (`CN=front-proxy-client`) and restart the `kube-apiserver` static pod.

#### Scenario: Eligible front-proxy cert is renewed from CA #3
- **WHEN** `front-proxy-client.crt` is within the renewal threshold and `kube-cert-renew.sh` runs
- **THEN** the renewed certificate is signed by `kubernetes-front-proxy-ca` with `CN=front-proxy-client` and `kube-apiserver` is restarted

### Requirement: Renewal preserves fullchain PEMs, SANs, and external kubeconfig
When `apiserver.crt` or `kubeadm.crt` is renewed by the timer, the renewal script SHALL rebuild the two-certificate fullchain PEM (new leaf followed by its issuing sub-CA), include `DNS:<kube_public_hostname>` (when set) and `kube_alt_names` in the `apiserver.crt` CSR, and refresh `/home/kubecreds/<kube_public_hostname>.kubeconfig`.

#### Scenario: Renewed apiserver cert retains fullchain and public SAN
- **WHEN** `apiserver.crt` is renewed by `kube-cert-renew.sh` on a cluster with `kube_public_hostname` set
- **THEN** `/etc/kubernetes/pki/apiserver.crt` contains 2 certificates chaining to `/etc/ipa/ca.crt` and retains `DNS:<kube_public_hostname>`

#### Scenario: Renewed admin cert retains fullchain and updates external kubeconfig
- **WHEN** `/home/kubecreds/kubeadm.crt` is renewed by `kube-cert-renew.sh` on a cluster with `kube_public_hostname` set
- **THEN** `/home/kubecreds/kubeadm.crt` contains 2 certificates (leaf + `kubeclusteradm` CA) and `/home/kubecreds/<kube_public_hostname>.kubeconfig` embeds the renewed fullchain certificate
