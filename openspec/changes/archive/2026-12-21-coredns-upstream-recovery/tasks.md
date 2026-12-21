# Tasks

## 1. Implement persistent CoreDNS recovery

- [x] 1.1 Add a focused CoreDNS recovery task file under `tasks/certs/` and include it from
      `tasks/certs/ipa-pki-swap.yml` after the Calico CA recovery gate.
- [x] 1.2 Read the existing ConfigMap and Deployment with the explicit admin kubeconfig and
      context; skip cleanly when CoreDNS is absent.
- [x] 1.3 Reconcile the default forward upstream to `orchestration_idm_ip` without changing
      unrelated Corefile content or enabling host networking.
- [x] 1.4 Gate the pod-template restart annotation on a stable hash of the current CA bundle
      and desired Corefile, and wait for complete rollout with explicit failure evidence.

## 2. Verify behavior

- [x] 2.1 Update molecule assertions to cover the IDM upstream, CA/Corefile-triggered rollout,
      and unchanged steady-state no-op.
- [x] 2.2 Run Ansible syntax checks and OpenSpec validation for this change.
- [x] 2.3 After a separately approved converge, verify private and public lookups through
      `10.96.0.10`, CoreDNS deployment health, and a no-change reconverge. Do not run a full
      reset as part of this validation step.
