# ceph-nfs-gateway Specification

## Purpose

Defines reliable NFS-Ganesha startup and verification for the orchestration Molecule cluster running in unprivileged containers.

## Requirements

### Requirement: Molecule NFS gateway compatibility is explicit
The orchestration Molecule Ceph configuration SHALL enable Ganesha's IO-flusher compatibility option for its containerized NFS gateway deployment.

#### Scenario: Containerized gateway renders compatibility option
- **WHEN** the shared orchestration Molecule Ceph variables are loaded for the NFS gateway phase
- **THEN** `ceph_nfs_allow_set_io_flusher_fail` is enabled
- **THEN** the rendered Ganesha configuration contains `Allow_Set_Io_Flusher_Fail = true;`

### Requirement: NFS gateway readiness is verified
Molecule verification SHALL check the rendered compatibility option and confirm that Ganesha is listening on TCP port 2049.

#### Scenario: Gateway verification passes
- **WHEN** the shared Molecule verification runs against an NFS gateway host
- **THEN** the rendered configuration contains the compatibility option
- **THEN** the host has a TCP listener on port 2049
