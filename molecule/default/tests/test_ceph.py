"""Ceph cluster, Ganesha export, and NFS client checks."""
import ipaddress
import json
import os
import uuid

import pytest
import testinfra.utils.ansible_runner

DOMAIN = os.environ.get("MOLECULE_DOMAIN", "orch.test")


def _inventory_hosts(group):
    if "MOLECULE_INVENTORY_FILE" not in os.environ:
        return []
    runner = testinfra.utils.ansible_runner.AnsibleRunner(
        os.environ["MOLECULE_INVENTORY_FILE"]
    )
    return runner.get_hosts(group)


testinfra_hosts = _inventory_hosts("all")


def _hostname(host):
    return host.check_output("hostname -f").strip()


def _require_group(host, group):
    if _hostname(host) not in _inventory_hosts(group):
        pytest.skip(f"{group} membership is not required on this host")


def _ceph_json(host, *arguments):
    short_name = host.check_output("hostname -s").strip()
    command = "podman exec ceph-mon-{} ceph {} -f json".format(
        short_name, " ".join(arguments)
    )
    with host.sudo():
        return json.loads(host.check_output(command))


def _default_ipv4_network(host):
    routes = json.loads(host.check_output("ip -j route show default"))
    device = routes[0]["dev"]
    interfaces = json.loads(
        host.check_output(f"ip -j -4 addr show dev {device} scope global")
    )
    address = next(
        item
        for interface in interfaces
        for item in interface["addr_info"]
        if item.get("family") == "inet"
    )
    return str(
        ipaddress.ip_interface(
            f"{address['local']}/{address['prefixlen']}"
        ).network
    )


def test_ceph_manager_runs_off_storage(host):
    _require_group(host, "mgrs")
    managers = set(_inventory_hosts("mgrs"))
    assert managers
    for group in ("mons", "osds", "mdss", "nfss"):
        assert not managers & set(_inventory_hosts(group))

    short_name = host.check_output("hostname -s").strip()
    with host.sudo():
        containers = host.check_output(
            "podman ps --format '{{.Names}}'"
        ).splitlines()
    assert f"ceph-mgr-{short_name}" in containers


def test_ceph_firewall_uses_trusted_without_public_source_shadow(host):
    _require_group(host, "ceph")
    network = _default_ipv4_network(host)
    with host.sudo():
        ports = set(
            host.check_output(
                "firewall-cmd --zone=trusted --list-ports"
            ).split()
        )
        services = set(
            host.check_output(
                "firewall-cmd --zone=trusted --list-services"
            ).split()
        )
        public_sources = set(
            host.check_output(
                "firewall-cmd --zone=public --list-sources"
            ).split()
        )

    assert network not in public_sources
    required_services = {
        "mons": {"ceph-mon"},
        "mgrs": {"ceph"},
        "osds": {"ceph"},
        "mdss": {"ceph"},
        "nfss": {"nfs"},
    }
    required_ports = {
        "mons": {"6789/tcp"},
        "mgrs": {"3300/tcp"},
        "nfss": {"2049/tcp"},
    }
    for group, expected in required_services.items():
        if host.check_output("hostname -f").strip() in _inventory_hosts(group):
            assert expected <= services
    for group, expected in required_ports.items():
        if host.check_output("hostname -f").strip() in _inventory_hosts(group):
            assert expected <= ports


def test_ceph_cluster_health(host):
    _require_group(host, "mons")
    if _hostname(host) != _inventory_hosts("mons")[0]:
        pytest.skip("cluster status is checked on the first monitor")

    status = _ceph_json(host, "status")
    assert len(status["quorum"]) == 1
    assert status["mgrmap"]["available"]

    osds = _ceph_json(host, "osd", "stat")
    assert osds["num_osds"] == 1
    assert osds["num_up_osds"] == 1
    assert osds["num_in_osds"] == 1

    pgstat = _ceph_json(host, "pg", "stat")["pg_summary"]
    pg_states = {
        state["name"]: state["num"]
        for state in pgstat["num_pg_by_state"]
    }
    assert pgstat["num_pgs"] == pg_states.get("active+clean", 0)

    filesystems = _ceph_json(host, "fs", "dump")["filesystems"]
    assert any(
        daemon["state"] == "up:active"
        for filesystem in filesystems
        for daemon in filesystem["mdsmap"]["info"].values()
    )


def test_ganesha_gateway(host):
    _require_group(host, "nfss")
    hostname = _hostname(host)
    with host.sudo():
        listener = host.run("ss -ltn 'sport = :2049'").stdout
        keytab = host.check_output("klist -k /etc/krb5.keytab")
        ganesha_conf = host.file("/etc/ganesha/ganesha.conf").content_string
        export = host.file(
            "/etc/ganesha/export.d/artefactrepo.conf"
        ).content_string
        pv_export = host.file(
            "/etc/ganesha/export.d/artefactrepo-pv.conf"
        ).content_string
    assert ":2049" in listener
    assert "Allow_Set_Io_Flusher_Fail = true;" in ganesha_conf
    assert f"nfs/{hostname}@{DOMAIN.upper()}" in keytab
    assert 'Pseudo = "/artefactrepo";' in export
    assert "SecType = krb5p;" in export
    assert "Name = CEPH;" in export
    assert 'Pseudo = "/artefactrepo-pv";' in pv_export
    assert "SecType = sys;" in pv_export


def test_ceph_client_round_trip(host):
    _require_group(host, "kube_node")
    path = f"/mnt/shared/ceph-molecule-{uuid.uuid4().hex}"
    file = f"{path}/nfs-smoke-test"
    with host.sudo():
        # Access a child key to trigger the wildcard IPA autofs map.
        mounted = host.run(f"ls {path}/ > /dev/null && stat {path}")
        assert mounted.rc == 0, mounted.stderr
        mount = host.check_output(
            f"findmnt -n -o SOURCE,OPTIONS --target {path}"
        )
        assert ":/artefactrepo" in mount
        assert "sec=krb5p" in mount
        payload = "ceph molecule NFS round trip"
        try:
            host.check_output(f"printf '%s' '{payload}' > {file}")
            assert host.check_output(f"cat {file}") == payload
        finally:
            host.run(f"rm -f {file}")
