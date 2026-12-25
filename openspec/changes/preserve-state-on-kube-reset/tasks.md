# Tasks

## 1. Narrow the reset cleanup

- [ ] 1.1 Update `tasks/delete-configuration.yml` so the reset removes Kubernetes packages/state but does not remove `containerd.io`, `/etc/containerd`, `/opt/containerd`, or `/var/lib/containerd`; verify the task diff retains the Kubernetes cleanup paths and contains no containerd state-deletion entry.
- [ ] 1.2 Update `tasks/delete-ipa-cleanup.yml` to retain revocation of discarded local certificates while removing the CA ACL unlink, CA disable, and CA deletion operations; verify the reset path has no `caacl-remove-ca`, `ca-disable`, or `ca-del` operation and still revokes certificates whose files are removed.
- [ ] 1.3 Update the `reset_kube` argument description and affected task comments to document that reset rebuilds Kubernetes state while preserving containerd and IPA PKI state; verify the documentation matches the delivered task behavior.

## 2. Preserve and repair containerd configuration

- [ ] 2.1 Keep `tasks/snippet_containerd.yml` configured with `containerd_config_default_write: False` and the existing `tasks/fix-requirements.yml` as the sole writer; verify no reset path or upstream task can rewrite `/etc/containerd/config.toml` independently.
- [ ] 2.2 Confirm the reset path uses the content-idempotent configuration deployment and immediate handler flush before CRI-dependent `kubeadm` operations; verify with a drifted configuration fixture that the required settings are amended, containerd restarts only when content changes, and all containerd state directories remain present.

## 3. Reconcile IPA PKI state in place

- [ ] 3.1 Extend `tasks/certs/ipa-ca-profile.yml` to compare an existing profile with its desired definition and amend drifted attributes in place, importing only absent profiles; verify with a drifted profile that its identity and CA/ACL relationships survive and a repeated reconciliation reports no duplicate-entry failure or unnecessary change.
- [ ] 3.2 Ensure the reset rebuild invokes the existing CA/ACL/profile-link and host-grant reconciliation before certificate enrollment and worker join; verify missing links and grants are added without recreating existing CAs or profiles and the join gates still require the expected CA and `kubernetesNodes` profile.

## 4. Add regression coverage and validate

- [ ] 4.1 Add molecule coverage that records containerd metadata and IPA CA/profile identities before an existing-host `reset_kube: true` run and asserts they remain after the rebuild; mirror any new shared test into the scenario-specific test links required by the role conventions, and verify the assertions run in the selected scenario.
- [ ] 4.2 Run the role's syntax/lint checks and the host-OS-matched `destroy → converge-monorepo → verify-monorepo` cycle to establish the cluster, then run `converge-monorepo` again with `reset_kube: true` on that existing cluster and `verify-monorepo`; verify all nodes are Ready and the preservation/drift assertions pass.
- [ ] 4.3 Run a `reset_kube: false` reconverge and the molecule verification gate; verify the reconverge is idempotent apart from explicitly permitted change reporting, then destroy the scenario after green.
