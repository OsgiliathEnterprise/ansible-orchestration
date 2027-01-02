# Proposal

## Why

The orchestration Molecule converge fails at the NFS gateway readiness gate because Ganesha 9.16 in the pinned unprivileged Podman container exits when `PR_SET_IO_FLUSHER` returns `EPERM`. The standalone Ceph Molecule configuration already enables Ganesha's compatibility option, but the orchestration shared Ceph variables omit it.

## What Changes

- Enable `ceph_nfs_allow_set_io_flusher_fail: true` only in the orchestration Molecule shared Ceph variables so the existing Ceph role renders `Allow_Set_Io_Flusher_Fail = true;` for the containerized gateway.
- Extend the shared Molecule verification to check the rendered compatibility option alongside the existing Ganesha listener and export checks.
- Preserve the pinned Ceph image, export declarations, Kerberos security, SELinux policy, and daemon mount arguments; no `tcharl.ceph` role code change is needed.

## Capabilities

### New Capabilities

- `ceph-nfs-gateway`: Molecule NFS gateway startup compatibility and verification.

### Modified Capabilities

None.

## Impact

Affects the orchestration Molecule shared Ceph variables, shared verification tests, and this change's planning artifacts. The proposal does not change production role defaults or live daemon state.
