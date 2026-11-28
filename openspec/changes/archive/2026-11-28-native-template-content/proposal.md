# Proposal

## Why

Six `ansible.builtin.copy: content:` tasks in this role deploy Jinja-shaped
configuration text (two of them literally render `templates/*.j2` through
`lookup('template')` — the `template` module reimplemented by hand), and five
of those hide multi-line config files as inline YAML heredocs: no syntax
highlighting, no linting, no `template`-module affordances (`validate:`,
lstrip/trim block control). Meanwhile eleven other `copy: content:` tasks
correctly shuttle slurped result bytes (certs, CSRs, keytab, CA bundles) per
the role's D1 shuttle design — those must NOT be touched. The convention that
separates the two needs to be stated once, in the monorepo rulebook
(`ansible/roles/AGENTS.md`), so every role converges on the same rule.

## What Changes

- Migrate 6 tasks from `copy: content:` to `ansible.builtin.template`:
  - `tasks/certs/ipa-cert-renewal.yml` — systemd `kube-cert-renew.service` and
    `kube-cert-renew.timer`: replace
    `content: "{{ lookup('template', '*.j2') }}"` with `template: src: *.j2`
    (the `.j2` files already exist in `templates/`).
  - `tasks/kube-install-join-node.yml` — node kubelet systemd drop-in
    (`20-orchestration.conf`), per-node `kubelet.conf`, and
    `/var/lib/kubelet/config.yaml`: extract the inline heredocs into new
    `templates/*.j2` files.
  - `tasks/certs/kube-apiserver-kubelet-client.yml` — master kubelet systemd
    drop-in: extract to a new `templates/*.j2` (kept separate from the node
    drop-in; they differ by `--node-ip`).
- Explicitly EXEMPT (no change): `copy: content:` tasks writing shuttled or
  runtime-computed bytes — `slurp | b64decode` certs/CSRs/keytabs/CA bundles
  (admin-user.yml, ipa-certs.yml, ipa-cert-renewal.yml keytab install,
  kube-install-join-node.yml CA/bundle installs and the CA comparison file)
  and the runtime-derived containerd config in `fix-requirements.yml`.
  `file:` is never a content replacement (it manages attributes only);
  `file:` remains correct for attribute-only tasks, which this role already
  uses properly.
- Constitution update: add the module-selection rule (with the shuttled-bytes
  exemption) to the Practices section of `ansible/roles/AGENTS.md`, alongside
  the existing "Prefer native modules over shell" table — wording must not
  contradict the existing `slurp + copy: content:` row (that row stays valid
  for shuttled bytes). Note: that file lives one level above the role root;
  it is the monorepo rulebook and the edit is monorepo-wide by intent.

No behavioral change: migrated templates must produce byte-identical files, so
steady-state reconverge stays all-changed=0.

## Capabilities

### New Capabilities
- `managed-file-deployment`: how the role deploys file content — Jinja-shaped
  configuration text is deployed with `ansible.builtin.template` from
  `templates/`; shuttled or runtime-computed bytes may use
  `ansible.builtin.copy: content:`; attribute-only operations use
  `ansible.builtin.file`; module migrations preserve byte-identical output.

### Modified Capabilities
<!-- none: kube-cert-renewal and kube-node-join requirements describe what is
     installed (units, kubelet.conf, kubelet config), not which module writes
     them; byte-identical output means no requirement changes. -->

## Impact

- Task files: `tasks/certs/ipa-cert-renewal.yml`,
  `tasks/kube-install-join-node.yml`,
  `tasks/certs/kube-apiserver-kubelet-client.yml`.
- New templates under `templates/` (node drop-in, master drop-in, node
  kubelet.conf, kubelet config.yaml); `kube-cert-renew.service.j2` /
  `kube-cert-renew.timer.j2` gain their first direct `template:` consumers.
- Monorepo docs: `ansible/roles/AGENTS.md` Practices section (constitution).
- Verification gate: full molecule cycle
  `destroy → converge-monorepo → verify-monorepo` plus reconverge for
  idempotence on the host-OS-matched scenario — the trailing-newline difference
  between `content: |` blocks and `.j2` files is the main idempotence risk and
  the cycle is the guard.
- No changes to shuttled-bytes tasks, handlers, defaults, or tests.
