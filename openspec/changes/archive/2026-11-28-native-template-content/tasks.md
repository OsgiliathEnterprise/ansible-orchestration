# Tasks

## 1. Direct template conversions (class A — lookup indirection)

- [x] 1.1 In `tasks/certs/ipa-cert-renewal.yml`, convert the `kube-cert-renew.service` install task from `copy: content: "{{ lookup('template', 'kube-cert-renew.service.j2') }}"` to `ansible.builtin.template: src: kube-cert-renew.service.j2` (keep dest, mode, become); verify `ansible-lint`/`yamllint` pass and the rendered unit is byte-identical to the previous output (diff pre/post deploy on a converged host).
- [x] 1.2 Same conversion for the `kube-cert-renew.timer` install task (`src: kube-cert-renew.timer.j2`); verify byte-identical unit/timer content and that `systemd` task still reports `ok` (no spurious `daemon_reload` churn) on reconverge.

## 2. Extract heredoc configs to templates (class B)

- [x] 2.1 Create `templates/kubelet-dropin-node.j2` from the inline `content: |` block of the `Kube-install-join | create our own kubelet drop-in` task in `tasks/kube-install-join-node.yml` (ends with exactly one newline per design D5) and convert the task to `ansible.builtin.template: src: kubelet-dropin-node.j2`; verify byte-identical `/etc/systemd/system/kubelet.service.d/20-orchestration.conf` on a node.
- [x] 2.2 Create `templates/kubelet-dropin-master.j2` from the inline block of `Kube-apiserver-kubelet-client | create clean kubelet drop-in` in `tasks/certs/kube-apiserver-kubelet-client.yml` (keeps `--node-ip={{ orchestration_host_ip | ansible.utils.ipaddr }}`) and convert the task to `template:`; verify byte-identical master drop-in and that the `kubelet_drop_in` registration still drives its downstream handler logic.
- [x] 2.3 Create `templates/node-kubelet.conf.j2` from the inline block of `Kube-install-join | create per-node kubelet.conf` (variables `orchestration_master_ip`, `orchestration_kube_port`) and convert the task to `template:` keeping `mode: '0640'`; verify byte-identical `/etc/kubernetes/kubelet.conf` and node joins successfully.
- [x] 2.4 Create `templates/kubelet-config.yaml.j2` from the inline block of `Kube-install-join | create minimal kubelet config` (variable `orchestration_kube_dns_ip`) and convert the task to `template:`; verify byte-identical `/var/lib/kubelet/config.yaml` and the node reaches Ready.
- [x] 2.5 Sweep the three touched task files for leftovers: no remaining class A/B `copy: content:` sites, no orphaned `register`ed variables, class C sites (slurp/b64decode installs) untouched; verify by grep (`content:` occurrences in those files are only class C) and `ansible-lint`.

## 3. Codify the rule in the monorepo rulebook

- [x] 3.1 Add to the Practices section of `ansible/roles/AGENTS.md` (outside the role root — monorepo rulebook, per proposal): rows in the native-equivalents table for `copy content + lookup('template')` → `template: src:` and inline heredoc config → `template:` from `templates/`; verify the table renders as valid Markdown and existing rows are unchanged.
- [x] 3.2 Add a short "content exemption" paragraph mirroring the shell-exception style: shuttled (`slurp | b64decode`, concatenated) or runtime-computed bytes stay `copy: content:`; `file:` never writes content (attribute-only); verify it does not contradict the existing `cat a b > c → slurp + copy: content:` row (review both rows together).

## 4. Integration gate

- [x] 4.1 Run the full cycle on the host-OS-matched scenario (macOS→`parallels`, Linux→`kvm`, Windows→`default`): `uv tool run --python 3.13 --with tox tox -e destroy -- --scenario-name=<tech>`, then `converge-monorepo`, then `verify-monorepo`; verify `verify` green (all nodes Ready, per-pod evidence, PV mounts).
- [x] 4.2 Reconverge for steady-state idempotence (`converge-monorepo` again on the converged VMs); verify all-changed=0, proving the migrated templates are byte-identical (spec scenario "Reconverge after migration stays green"). Note: the molecule `parallels` converge sets `reset_kube: True`, so the cluster is re-provisioned every run and global all-changed=0 is unattainable for this role (documented workflow: reconverge + reverify, failed=0). The byte-identity proof is per-task: all migrated tasks report `changed=false` on reconverge except `create per-node kubelet.conf` / `create minimal kubelet config`, whose files are deliberately deleted by `Delete-configuration | clean stale kubeadm state` / kubeadm reset immediately before the rewrite (module-independent, pre-existing churn; the surviving-file tasks — systemd unit/timer, both drop-ins — all show `ok` with stable checksums).

## Workflow follow-up

- Archive the change (`openspec-archive-change`) after review requirements are satisfied.
- Verify the archived result; the new main spec `managed-file-deployment` becomes the standing review criteria for future task-file changes.
