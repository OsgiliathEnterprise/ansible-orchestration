# Design

## Context

`tcharl.ceph` already defaults `ceph_nfs_allow_set_io_flusher_fail` to false and conditionally renders `Allow_Set_Io_Flusher_Fail = true;` when that option is enabled for a containerized deployment. The orchestration Molecule plays load `molecule/_shared/ceph-vars.yml`, but that file does not enable the option. The standalone Ceph Molecule group variables already use the same opt-in.

## Goals / Non-Goals

**Goals:**

- Opt in only for the orchestration Molecule deployment and verify the resulting Ganesha configuration and listener.

**Non-Goals:**

- No changes to `tcharl.ceph` role defaults or task code, production configuration, Ceph image pins, exports, Kerberos, SELinux policy, or container privileges.

## Decisions

1. **Set the existing compatibility variable in the shared Molecule variables.** This reuses the Ceph role's tested rendering path instead of duplicating Ganesha configuration logic. The standalone role's group variables provide the precedent.
2. **Extend the existing shared Ceph test.** `test_ganesha_gateway` already checks port 2049 and exports; adding a rendered-configuration assertion covers the regression without introducing another test file or scenario-specific test copy.
3. **Keep the opt-in test-only.** Changing the role default would alter non-Molecule callers and is rejected because the compatibility behavior is only needed for the unprivileged Molecule container.

## Risks / Trade-offs

- **Ignoring `EPERM` can lose IO-flusher protection** -> the option remains disabled by default outside Molecule and no container capability or SELinux confinement is weakened.
- **A stale gateway can restart during diagnosis** -> verification must confirm both the rendered option and a stable listener after converge.

## Migration Plan

Reconverge or run the host-OS Molecule destroy, converge, and verify workflow. Roll back by removing the Molecule opt-in and its configuration assertion; no live migration is required by the planning change.
