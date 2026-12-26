# Design

## Context

The current `reset_kube: true` path runs `delete.yml` before the normal requirements and bring-up tasks. `delete-configuration.yml` removes containerd packages and state directories, while `delete-ipa-cleanup.yml` revokes certificates and then disables/deletes the `kubeclusteradm` CA. The later certificate chain can recreate some objects, but the reset has already invalidated runtime state and made CA fetches dependent on a destructive recreate cycle. The existing `fix-requirements.yml` is the sole writer of `/etc/containerd/config.toml`; the upstream containerd role's writer is deliberately disabled.

The profile helper currently creates a profile only when it is absent. It does not amend an existing profile whose desired attributes have drifted. CA/ACL/profile-link and host-grant helpers already use read-only checks before mutation, which is the pattern to retain.

## Goals / Non-Goals

**Goals:**

- Make an explicit reset a recoverable Kubernetes rebuild on an existing host.
- Preserve containerd runtime state and IPA PKI anchors while repairing desired configuration and profile state.
- Keep certificate revocation limited to local certificate material that is actually discarded.
- Prove the behavior with an existing-host reset and a subsequent no-reset reconverge.

**Non-Goals:**

- Preserve running Kubernetes workloads, Helm releases, or pod data through a reset; those remain intentionally drained/deleted.
- Rotate or replace the IPA CA as part of reset, or change the normal `reset_kube: false` converge behavior.
- Re-enable the upstream containerd configuration writer or introduce a second configuration owner.

## Decisions

### D1 — Narrow reset to Kubernetes-specific teardown

Keep the existing drain, node deletion, `kubeadm reset`, and stale kubeconfig/PKI cleanup. Remove containerd package/state deletion and IPA CA/ACL/profile deletion from that path. This preserves the explicit rebuild operation without making it a second runtime/PKI destruction mechanism.

**Alternative rejected:** disable `reset_kube` entirely. That would remove the recovery operation needed for a broken cluster instead of making the operation safe.

### D2 — Reconcile containerd configuration without deleting runtime state

Retain containerd packages and `/etc/containerd`, `/opt/containerd`, and `/var/lib/containerd`. Stop or restart the service only as needed for the rebuild. Let the existing `fix-requirements.yml` path derive and deploy the desired configuration content, then flush the containerd handler before CRI-dependent `kubeadm` operations when content changed.

**Alternative rejected:** delete `/var/lib/containerd` and recreate it, or let `geerlingguy.containerd` write the file again. The first reintroduces the metadata failure; the second reintroduces the two-writer oscillation.

### D3 — Preserve and amend IPA PKI objects

Keep certificate revocation for discarded local certificates, but do not disable, unlink, or delete the `kubeclusteradm` CA, its ACL, or existing profiles during reset. Reuse the existing ensure/link/host-grant helpers to repair missing relationships. Extend profile reconciliation so an existing profile is compared with its desired definition and amended in place when attributes differ; only absent profiles are imported.

**Alternative rejected:** delete and recreate CA #2 or profiles. That causes the missing-CA join failure and discards IPA state unnecessarily. **Alternative rejected:** only reuse existing profiles without checking attributes, which leaves drift unrepaired.

### D4 — Preserve ordering and make mutations truthful

Keep the existing high-level order: reset cleanup, requirements/containerd deployment, master bring-up, IPA PKI reconciliation, then worker join. The join gates must continue to require the expected CA and `kubernetesNodes` profile before enrollment. Shell-based IPA mutations must use read-only probes and deterministic mutation markers for `changed_when`; no blanket change suppression.

## Risks / Trade-offs

- **Preserved containerd snapshots can be stale after a Kubernetes reset** → Limit deletion to Kubernetes-owned state, validate CRI and cluster health, and require a separate explicit operation for any future runtime-state purge.
- **Amending profiles can affect certificate issuance** → Change only required profile attributes, retain existing CA relationships, revoke discarded certificates, and verify issuance, renewal, and node join.
- **IPA CLI add/modify operations are not all idempotent** → Use read-only before/after probes and marker-based change reporting, with repeated reconciliation tested.
- **Reset remains workload-destructive** → Document and test that Helm/drain/node cleanup still occurs; do not claim workload preservation.

## Migration Plan

1. Implement the task and helper changes with focused static checks and syntax validation.
2. On the host-OS-matched molecule scenario, converge once to establish an existing cluster, record containerd metadata and IPA CA/profile state, then run `reset_kube: true`.
3. Verify the reset preserves the recorded runtime/PKI anchors, repairs deliberately introduced configuration/profile drift, and finishes with all nodes Ready.
4. Run a `reset_kube: false` reconverge for idempotence and rerun molecule verification; destroy the scenario after green.
5. Roll back by reverting the role change. No state migration is needed because the new reset path preserves existing containerd and IPA objects; operators should avoid the old destructive reset on important state.
