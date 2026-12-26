# ipa-pki-bootstrap — Delta

## ADDED Requirements

### Requirement: Reset preserves IPA PKI infrastructure
When `reset_kube` is true, the role SHALL NOT delete the `kubeclusteradm` CA, its CA ACL, or existing global certificate profiles. Existing IPA PKI infrastructure SHALL remain available for certificate issuance and worker CA fetches after the Kubernetes rebuild.

#### Scenario: Existing CA and profiles survive reset
- **WHEN** `reset_kube` is true on a cluster with an existing `kubeclusteradm` CA and certificate profiles
- **THEN** the CA, its CA ACL, and the existing profiles are not deleted
- **AND** workers can fetch the CA certificates needed for join

### Requirement: Reset amends IPA PKI state in place
When reset finds drift in required certificate profiles, CA/ACL/profile links, or host grants, the role SHALL amend the existing objects and add only missing required relationships. It SHALL create only missing required objects, SHALL NOT delete and recreate existing profiles or CAs, and SHALL report no duplicate-entry failure when reconciliation is repeated.

#### Scenario: Drifted profile is amended without recreation
- **WHEN** an existing required certificate profile differs from its desired definition
- **THEN** the role amends that profile in place while preserving its identity and existing CA/ACL relationships
- **AND** a subsequent reconciliation reports no duplicate-entry failure

#### Scenario: Missing profile link is repaired
- **WHEN** a required certificate profile is not linked to the `kubeclusteradm` CA ACL
- **THEN** the role adds the missing profile link without recreating the profile or CA

#### Scenario: Missing host grant is repaired without broad replacement
- **WHEN** a kube host is missing from the required CA ACL host grants
- **THEN** the role adds that host grant while preserving existing grants and profiles
