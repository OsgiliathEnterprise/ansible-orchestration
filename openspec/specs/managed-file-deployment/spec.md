# managed-file-deployment Specification

## Purpose

Defines which Ansible module the role must use to deploy managed files —
template for Jinja-shaped configuration text, copy for shuttled or
runtime-computed bytes, file for attribute-only operations — so file content
stays lintable, diffable, and byte-stable across converges.

## Requirements

### Requirement: Template-renderable config uses ansible.builtin.template
When a task deploys a file whose content is Jinja-shaped configuration text,
the role SHALL deploy it with `ansible.builtin.template` reading from
`templates/`, and SHALL NOT use `ansible.builtin.copy` with `content:` —
including the indirection `content: "{{ lookup('template', ...) }}"` and
inline multi-line heredoc blocks.

#### Scenario: Rendered systemd unit drops the lookup indirection
- **WHEN** a task writes file content produced by `lookup('template', '*.j2')`
- **THEN** the task uses `ansible.builtin.template` with `src:` pointing at the same `.j2` file under `templates/`

#### Scenario: Inline heredoc config is extracted to a template
- **WHEN** a task deploys multi-line configuration text (with or without Jinja variables) as an inline `content: |` block
- **THEN** the text lives in a `templates/*.j2` file and the task deploys it with `ansible.builtin.template`

### Requirement: Shuttled or computed bytes keep copy content
The role SHALL allow `ansible.builtin.copy` with `content:` when the content
is data, not configuration: bytes obtained from `ansible.builtin.slurp`
(decoded via `b64decode`, including concatenations of such bytes) or values
computed at runtime from command output.

#### Scenario: Cert and keytab shuttles are untouched
- **WHEN** a task installs slurped certificate, CSR, keytab, or CA-bundle bytes
- **THEN** the task keeps `copy: content:` with the slurped value, and migrating it to `template:` is a defect

#### Scenario: Runtime-derived config keeps copy content
- **WHEN** the content is derived at runtime from a command's stdout (e.g. the containerd config transformed from `containerd config default`)
- **THEN** the task keeps `copy: content:` with the computed variable

### Requirement: Attribute-only operations use ansible.builtin.file
The role SHALL manage file and directory attributes (create directory,
remove, touch, mode/owner changes without content) with
`ansible.builtin.file`; `copy` SHALL NOT be used to create empty files or
directories.

#### Scenario: Marker and directory tasks use file
- **WHEN** a task only needs a directory to exist, a path removed, or a timestamp touched
- **THEN** the task uses `ansible.builtin.file` with the corresponding `state:`

### Requirement: Module migrations preserve byte-identical output
When a file's deployment module changes (copy to template or equivalent), the
migrated task SHALL produce byte-identical file content so that a steady-state
reconverge reports zero changed tasks.

#### Scenario: Reconverge after migration stays green
- **WHEN** the role reconverges on an already-converged host after a copy-to-template migration
- **THEN** the migrated tasks report `ok` (not `changed`), including trailing-newline equivalence with the previously deployed bytes

### Requirement: Module-selection rule lives in the monorepo rulebook
The module-selection taxonomy above (including the shuttled-bytes exemption)
SHALL be stated in the Practices section of `ansible/roles/AGENTS.md`, without
contradicting the existing `slurp + copy: content:` guidance.

#### Scenario: Rulebook carries the rule
- **WHEN** an agent or reviewer inspects the Practices section of `ansible/roles/AGENTS.md`
- **THEN** it finds the content-shape-to-module table with the explicit shuttled/computed-bytes exemption
