# Tasks

## 1. Molecule compatibility opt-in

- [x] 1.1 Add `ceph_nfs_allow_set_io_flusher_fail: true` to `molecule/_shared/ceph-vars.yml` and verify the parsed YAML contains the enabled boolean.

## 2. Regression verification and documentation

- [x] 2.1 Extend `test_ganesha_gateway` to assert the rendered `Allow_Set_Io_Flusher_Fail = true;` option and verify test collection and linting.
- [x] 2.2 Run the platform documentation update and confirm the documentation build succeeds.
- [x] 2.3 Run the macOS Parallels destroy, converge-monorepo, verify-monorepo, and reconverge workflow; confirm Ganesha remains active, port 2049 listens, and verification passes.

## Workflow follow-up

- Archive the change after implementation and verification are green.
