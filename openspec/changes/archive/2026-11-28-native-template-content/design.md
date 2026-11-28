# Design

## Context

See proposal.md - Why. The role's 19 `copy: content:` sites fall into three
behavioral classes:

```
 A. template-in-disguise (2)   copy content: "{{ lookup('template','x.j2') }}"
                               → ipa-cert-renewal.yml systemd unit/timer tasks
 B. inline heredoc config (4)  copy content: | ... jinja vars ...
                               → node drop-in, node kubelet.conf, kubelet
                                 config.yaml, master kubelet drop-in
 C. shuttled/computed bytes(11) copy content: "{{ slurped | b64decode }}"
                               → certs, CSRs, keytab, CA bundles, containerd
                                 config (runtime-derived)
```

Constraints: the standing gate is the full molecule cycle on the host-OS-matched
scenario plus a steady-state reconverge that must report all-changed=0
(`steady-state-idempotence` spec); design D1 of the shuttle pattern (slurp +
`copy: content:`, no base64-in-stdout) is binding; `ansible/roles/AGENTS.md`
already blesses `slurp + copy: content:` for file concatenation, so the new
rule must carve out class C rather than conflict with that row.

## Goals / Non-Goals

**Goals:**
- Classes A and B deploy via `ansible.builtin.template` from `templates/`.
- Class C stays `copy: content:`, documented as the exemption.
- Byte-identical output for every migrated file (reconverge stays all-changed=0).
- The taxonomy is codified once in the monorepo rulebook.

**Non-Goals:**
- No change to what is deployed (same files, same bytes, same handlers/notify).
- No migration of class C sites, `copy: src:` sites, or `copy: remote_src:`
  backup/rename tasks.
- No new `validate:` hooks on the migrated templates (nice-to-have, deferred).
- No sweep of other roles for class A/B sites (rulebook applies going forward).

## Decisions

**D1 — Taxonomy drives module choice (not a blanket ban on `copy: content:`).**
`file:` cannot write content, so "replace copy with file" is only ever about
attribute-only tasks (already compliant). A blanket "no `copy: content:`" rule
would force binary keytab/CA bytes through Jinja string handling — a corruption
hazard that also contradicts D1-shuttle design. Choice: content-shape table
(template / copy-content-exempt / file), as specified in
`specs/managed-file-deployment/spec.md`. Alternative rejected: blanket template
migration.

**D2 — Two separate drop-in templates, not one conditional.**
The node drop-in (`kube-install-join-node.yml`) and master drop-in
(`kube-apiserver-kubelet-client.yml`) differ only by `--node-ip={{ ... }}`.
One template with a `when`-style Jinja conditional would couple two files that
live in different task flows and evolve independently; two small templates
(`kubelet-dropin-node.j2`, `kubelet-dropin-master.j2`) keep each readable.
Alternative rejected: shared template + flag variable.

**D3 — Fully-static node drop-in goes to `templates/`, not `files/`.**
It has zero Jinja today, so `copy: src: files/...` would satisfy the taxonomy,
but pairing it with the master variant in `templates/` keeps the two drop-ins
side by side and absorbs the one variable if node args grow. Alternative
considered: `files/` for the static one.

**D4 — Runtime-derived containerd config stays `copy: content:`.**
`fix-requirements.yml` derives content from live `containerd config default`
stdout + regex rewrites. A template would falsely claim the content is static
and drift from the daemon's actual defaults on upgrade. Covered by the class C
exemption ("computed at runtime from command output").

**D5 — Byte-identity discipline for extracted templates.**
`copy: content: |` (YAML block scalar) emits exactly one trailing newline.
Extracted `.j2` files MUST end with exactly one newline and no other
whitespace changes; no `trim_blocks`/`lstrip_blocks` assumptions beyond what
the existing `.j2` files already do. Verification per file: render before and
after migration and diff (e.g. run the molecule instance once pre-change,
compare `sha256sum` of each migrated dest post-change), or rely on the
reconverge's all-changed=0 gate to catch any mismatch.

**D6 — Rulebook wording extends, never contradicts, the existing table.**
Add rows to the `ansible/roles/AGENTS.md` Practices table
(`lookup('template')` indirection → `template: src:`; inline heredoc config →
`template:` from `templates/`) plus a short "content exemption" paragraph
mirroring the existing shell-exception pattern: shuttled/computed bytes stay
`copy: content:`; `file:` never writes content. The existing
`cat a b > c → slurp + copy: content:` row stays as-is (it is class C).

## Risks / Trade-offs

- [Trailing-newline or whitespace drift makes first reconverge report
  `changed` on migrated files] → D5 byte-diff verification before pushing;
  the all-changed=0 reconverge gate catches residual drift.
- [`.j2` extraction silently changes Jinja evaluation timing — `{{ lookup }}`
  at content time vs template render time] → both render controller-side with
  identical variable context; systemd unit files have no env-dependent
  lookups. Verified by the molecule cycle.
- [Rulebook is monorepo-wide but only this role is migrated now — other roles
  keep class A/B sites] → accepted: the rule is forward-looking; per-role
  sweeps are separate changes.
- [`templates/` grows by 4 files; template module's controller-side render is
  marginally heavier than a content string] → negligible; consistency and
  lintability win.

## Migration Plan

1. Convert the two `lookup('template')` unit/timer tasks (trivial, `.j2` exists).
2. Extract the four heredoc configs to `templates/*.j2` per D2/D3, keeping
   byte-identical output (D5).
3. Update `ansible/roles/AGENTS.md` Practices section (D6).
4. Gate: `destroy → converge-monorepo → verify-monorepo` + reconverge
   (all-changed=0) on the host-OS-matched scenario.
Rollback: pure task-file/template revert; no state or data migration.

## Open Questions

- Whether to add `validate:` to the kubelet `config.yaml` template (YAML
  sanity check at deploy time). Defer: it changes failure modes mid-cycle and
  is independent of this migration.
