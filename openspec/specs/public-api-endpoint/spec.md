# Public API Endpoint

## Purpose

Defines the opt-in consumer contract for exposing the Kubernetes API server under a public hostname (`kube_public_hostname`) through an external reverse proxy, covering public serving-certificate SANs, service-scoped front-proxy trust, and portable consumer kubeconfig generation.

## Requirements

### Requirement: Opt-in public API hostname is disabled by default
The role SHALL expose `kube_public_hostname` (default empty) and `kube_public_tls_externally_managed` (default `true`). When `kube_public_hostname` is empty, the role SHALL NOT create public service principals, add external `--requestheader-allowed-names` entries, or write an external consumer kubeconfig.

#### Scenario: Default cluster has no external endpoint artifacts
- **WHEN** the role converges with `kube_public_hostname` unset or empty
- **THEN** `--requestheader-allowed-names` remains `front-proxy-client` and no external consumer kubeconfig file is created under `{{ kube_credential_folder }}`

### Requirement: Public hostname SAN on API server serving certificate
When `kube_public_hostname` is non-empty, the system SHALL register FreeIPA service principal `HTTP/<kube_public_hostname>` managed by the master host and SHALL include `DNS:<kube_public_hostname>` in the API server serving certificate's Subject Alternative Names.

#### Scenario: Fresh or upgraded cluster carries the public DNS SAN
- **WHEN** the role converges with `kube_public_hostname` set to `platform.osgiliath.net`
- **THEN** service principal `HTTP/platform.osgiliath.net` exists in FreeIPA managed by the master host
- **THEN** `/etc/kubernetes/pki/apiserver.crt` carries `DNS:platform.osgiliath.net` in its Subject Alternative Name extension

#### Scenario: Adding public hostname to a live cluster re-issues apiserver cert
- **WHEN** a previously converged cluster is re-converged with a newly configured `kube_public_hostname` while `apiserver.crt` is still far from expiry
- **THEN** the certificate decision gate detects the missing `DNS:<kube_public_hostname>` SAN, re-issues `apiserver.crt` with that SAN, and restarts `kube-apiserver` without `reset_kube`

### Requirement: Service-scoped front-proxy authorization for public hostname
When `kube_public_hostname` is non-empty, the system SHALL create FreeIPA service principal `HTTPS/<kube_public_hostname>`, grant only that service principal (besides the master host) on `kubernetes-front-proxy-ca-acl` with `caIPAserviceCert`, and set `--requestheader-allowed-names=front-proxy-client,<kube_public_hostname>` on `kube-apiserver`.

#### Scenario: Public service principal is authorized as an authenticating proxy
- **WHEN** the role converges with `kube_public_hostname` set to `platform.osgiliath.net`
- **THEN** `kubernetes-front-proxy-ca-acl` grants `HTTPS/platform.osgiliath.net` without enabling `usercat=all` or `servicecat=all`
- **THEN** `kube-apiserver` allows `front-proxy-client` and `platform.osgiliath.net` in `--requestheader-allowed-names`

### Requirement: Portable external consumer kubeconfig generation
When `kube_public_hostname` is non-empty, the master SHALL render a root-only (`0600`) self-contained consumer kubeconfig at `{{ kube_credential_folder }}/<kube_public_hostname>.kubeconfig` targeting `https://<kube_public_hostname>` with embedded fullchain client certificate and key, leaving `/etc/kubernetes/admin.conf` pointing at the internal master address.

#### Scenario: Externally managed ACME TLS omits internal CA anchor
- **WHEN** `kube_public_hostname` is `platform.osgiliath.net` and `kube_public_tls_externally_managed` is `true`
- **THEN** `/home/kubecreds/platform.osgiliath.net.kubeconfig` has `server: https://platform.osgiliath.net`, embeds fullchain `client-certificate-data` and `client-key-data`, and omits `certificate-authority` and `certificate-authority-data`
- **THEN** `/etc/kubernetes/admin.conf` continues to target the internal master hostname and internal CA

#### Scenario: Internal PKI TLS embeds FreeIPA CA chain
- **WHEN** `kube_public_hostname` is `platform.osgiliath.test` and `kube_public_tls_externally_managed` is `false`
- **THEN** `/home/kubecreds/platform.osgiliath.test.kubeconfig` embeds the FreeIPA root and `kubernetes-ca` chain in `certificate-authority-data`
