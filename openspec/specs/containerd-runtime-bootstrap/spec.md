# containerd-runtime-bootstrap Specification

## Purpose

Guarantees that the CRI runtime the kube bring-up tasks talk to is always the daemon running the role-deployed `/etc/containerd/config.toml`: the config write and the containerd restart form one atomic unit from the play's perspective, so fresh installs never hand `kubeadm` a daemon serving a stale configuration while steady-state converges stay change-free.

## Requirements

### Requirement: Containerd daemon runs the role-deployed configuration before kube bring-up
The role SHALL guarantee that, once `Fix Requirements | Deploy containerd configuration` reports a change, the `containerd` service has been restarted with the deployed `/etc/containerd/config.toml` before any later task in the same play interacts with the CRI runtime (CRI facts, `kubeadm init`, `kubeadm join`). The restart SHALL be triggered by flushing the `containerd` refresh handler immediately after the deploy task, not deferred to end of play.

#### Scenario: Fresh install serves the deployed configuration
- **WHEN** a freshly provisioned host converges and the containerd configuration task writes a new `/etc/containerd/config.toml`
- **THEN** containerd is restarted before `kubeadm init` / `kubeadm join` runs
- **AND** `kubeadm` preflight connects to the CRI v1 runtime API successfully (no `unknown service runtime.v1.RuntimeService`)

#### Scenario: Steady state keeps zero-change converge
- **WHEN** the derived configuration already matches the deployed `/etc/containerd/config.toml`
- **THEN** the deploy task reports `changed=false`, no handler is queued
- **AND** the flush task is a no-op and the host reports no change for the containerd tasks

### Requirement: Worker join reaches the profile gate dependency
Because the master's `kubeadm init` must succeed for the `kubernetesNodes` certificate profile to be created, a converged cluster SHALL reach worker join without the profile-readiness gate exhausting its retry budget on a healthy control plane.

#### Scenario: Workers join after master bring-up
- **WHEN** the role converges a fresh master and worker topology
- **THEN** the master's `kubeadm init` succeeds on first attempt
- **AND** workers observe the `kubernetesNodes` profile within the gate's retry budget and join the cluster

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
