# containerd-runtime-bootstrap — Delta

## ADDED Requirements

### Requirement: Reset preserves containerd state
When `reset_kube` is true, the role SHALL NOT remove containerd packages or the `/etc/containerd`, `/opt/containerd`, and `/var/lib/containerd` state directories. Existing containerd runtime state SHALL survive the Kubernetes reset so subsequent CRI operations can use the preserved metadata.

#### Scenario: Populated containerd state survives reset
- **WHEN** `reset_kube` is true on a host with populated containerd state
- **THEN** `/var/lib/containerd` and the other containerd state directories are not deleted
- **AND** containerd remains available for `kubeadm init` or node join

### Requirement: Reset amends containerd configuration before CRI use
When reset requires containerd configuration changes, the role SHALL amend `/etc/containerd/config.toml` in place to the desired settings and restart containerd before any subsequent CRI-dependent `kubeadm` operation when the configuration changed.

#### Scenario: Drifted configuration is repaired without deleting state
- **WHEN** an existing containerd configuration lacks a required SELinux, AppArmor, or systemd-cgroup setting
- **THEN** the role updates `/etc/containerd/config.toml` in place
- **AND** containerd is restarted before `kubeadm init` or `kubeadm join` runs

#### Scenario: Correct configuration is not restarted unnecessarily
- **WHEN** the deployed containerd configuration already matches the desired content
- **THEN** no configuration rewrite or containerd restart is triggered by that drift check
