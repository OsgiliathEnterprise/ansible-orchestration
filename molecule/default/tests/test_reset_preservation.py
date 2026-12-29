"""Existing-host reset preservation and drift-repair coverage."""
import os
import re

import pytest

DOMAIN = os.environ.get("MOLECULE_DOMAIN", "orch.test")


def _kube_hosts():
    if "MOLECULE_INVENTORY_FILE" not in os.environ:
        return []
    from testinfra.utils import ansible_runner

    runner = ansible_runner.AnsibleRunner(
        os.environ["MOLECULE_INVENTORY_FILE"]
    )
    return sorted(
        runner.get_hosts("kube_master") + runner.get_hosts("kube_node")
    )


testinfra_hosts = _kube_hosts()
SNAPSHOT_DIR = "/run/molecule-reset-preservation"


def _snapshot(host, name):
    with host.sudo():
        snapshot = host.file(f"{SNAPSHOT_DIR}/{name}")
        if not snapshot.exists:
            pytest.skip("existing-host reset snapshot is not present")
        return snapshot.content.decode()


def _require_master(host):
    hostname = host.run("hostname").stdout.strip()
    if hostname != f"master.{DOMAIN}":
        pytest.skip("IPA snapshots are recorded on the master")


def _identities(text):
    return sorted(
        line.strip()
        for line in text.splitlines()
        if line.startswith(("ca=", "profile="))
    )


def test_containerd_state_identity_survives_reset(host):
    before = _snapshot(host, "containerd.before")
    after = _snapshot(host, "containerd.after")
    assert before == after, (
        "containerd version or directory identity changed during reset"
    )
    for path in ("/etc/containerd", "/var/lib/containerd"):
        assert f"path={path} exists=True" in after, f"{path} was removed"
    with host.sudo():
        active = host.run("systemctl is-active --quiet containerd")
        assert active.rc == 0, "containerd is not active after reset"


def test_containerd_configuration_drift_is_repaired(host):
    _snapshot(host, "containerd.before")
    with host.sudo():
        config = host.file("/etc/containerd/config.toml").content.decode()
    for key in ("enable_selinux", "disable_apparmor", "SystemdCgroup"):
        pattern = rf"(?m)^[ \t]*{key}[ \t]*=[ \t]*true[ \t]*$"
        assert re.search(pattern, config), f"{key} was not repaired to true"


def test_ipa_identities_survive_reset(host):
    _require_master(host)
    before = _identities(_snapshot(host, "ipa.before"))
    after = _identities(_snapshot(host, "ipa.after"))
    assert before, "no IPA identities were recorded"
    assert before == after, (
        "CA certificates or certificate profiles changed identity"
    )
    assert any(line.startswith("ca=kubeclusteradm ") for line in before)
    assert any(
        line.startswith("ca=kubernetes-front-proxy-ca ") for line in before
    )
    assert {
        "profile=kubeAdministrators",
        "profile=kubernetesNodes",
        "profile=kubeControllerManager",
        "profile=kubeScheduler",
        "profile=kubeFrontProxy",
    }.issubset(before)


def test_ipa_profile_and_acl_drift_are_repaired(host):
    _require_master(host)
    after = _snapshot(host, "ipa.after")
    kubeclusteradm_acl = after.split("acl=kubeclusteradm\n", 1)[1].split(
        "acl=kubernetes-ca", 1
    )[0]
    kubernetes_acl = after.split("acl=kubernetes-ca\n", 1)[1].split(
        "acl=kubernetes-front-proxy-ca", 1
    )[0]
    front_proxy_acl = after.split("acl=kubernetes-front-proxy-ca\n", 1)[1]
    assert (
        "Profiles:" in kubeclusteradm_acl
        and "kubeScheduler" in kubeclusteradm_acl
    )
    assert (
        "Hosts:" in kubernetes_acl
        and f"master.{DOMAIN}" in kubernetes_acl
    )
    assert (
        "Hosts:" in front_proxy_acl
        and f"master.{DOMAIN}" in front_proxy_acl
    )
    assert (
        "profile-subject=policyset.serverCertSet.1.default.params.name="
        "CN=system:kube-scheduler, O=system:masters"
    ) in after
