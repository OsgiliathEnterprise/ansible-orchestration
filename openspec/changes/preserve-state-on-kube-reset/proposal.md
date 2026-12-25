# Proposal

## Why

`reset_kube: true` currently couples Kubernetes teardown with deletion of containerd runtime state and the `kubeclusteradm` IPA CA. On an existing host, that removes state needed by `kubeadm` and leaves workers unable to fetch the client CA, so the reset path fails instead of repairing the cluster. The reset path needs to rebuild Kubernetes-specific state while preserving the runtime and IPA anchors that the rebuilt cluster still uses.

## What Changes

- Keep `reset_kube: true` as the explicit Kubernetes reset/rebuild operation; `reset_kube: false` remains the normal, non-destructive converge path.
- During reset, preserve containerd packages and state, including `/etc/containerd`, `/opt/containerd`, and `/var/lib/containerd`. Ensure containerd is installed and running, and amend `/etc/containerd/config.toml` in place to the desired SELinux, AppArmor, and systemd-cgroup settings instead of deleting and recreating it.
- During reset, revoke IPA-signed certificates whose local certificate material is being removed, but preserve the `kubeclusteradm` CA, its CA ACL, and the existing global certificate profiles. Reconcile required CA/ACL/profile membership, profile attributes, and host grants in place: amend drifted profiles rather than deleting and recreating them, create only missing required objects, and repair missing links.
- Retain the Kubernetes-specific drain, node deletion, `kubeadm reset`, and stale kubeconfig/PKI cleanup needed for a rebuild. Do not change certificate revocation for material that is actually discarded.

## Capabilities

### New Capabilities
- None.

### Modified Capabilities
- `kube-drain-reset`: define the reset scope and preservation boundaries while retaining the existing helm/drain ordering.
- `containerd-runtime-bootstrap`: require reset to preserve containerd state and amend the deployed configuration before CRI-dependent bring-up.
- `ipa-pki-bootstrap`: require reset to retain the IPA CA/ACL/certificate profiles and reconcile them without introducing missing-CA join failures.

## Impact

Affected role tasks include the reset/cleanup flow, containerd requirements and configuration deployment, and IPA CA/profile reconciliation. Molecule converge and verification coverage must exercise an existing-host reset with `reset_kube: true`, not only a fresh VM. This is a behavior change for explicit resets only; it does not change the `reset_kube: false` path, inventories, or external APIs.
