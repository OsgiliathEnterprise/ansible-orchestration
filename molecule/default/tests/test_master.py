import testinfra.utils.ansible_runner
"""Role testing files using testinfra."""
import base64
import json
import os
import re
import uuid
import yaml

DOMAIN = os.environ.get("MOLECULE_DOMAIN", "orch.test")

testinfra_hosts = testinfra.utils.ansible_runner.AnsibleRunner(
    os.environ["MOLECULE_INVENTORY_FILE"]
).get_hosts("kube_master")


def _all_containers_ready(pod):
    """True when the pod reports container statuses and every container is ready.

    An empty status (pod not started yet) counts as NOT ready."""
    cs = (pod.get("status") or {}).get("containerStatuses") or []
    return bool(cs) and all(c.get("ready") for c in cs)


def _not_ready_names(items):
    """Names of pods from a `kubectl get pods -o json` payload that are not fully ready."""
    return [p["metadata"]["name"] for p in items if not _all_containers_ready(p)]


def _worker_hosts():
    """Derive the worker hosts from molecule's inventory (all kube_node members)."""
    if "MOLECULE_INVENTORY_FILE" not in os.environ:
        return []  # conftest skips the run when outside molecule
    from testinfra.utils import ansible_runner

    return sorted(
        ansible_runner.AnsibleRunner(os.environ["MOLECULE_INVENTORY_FILE"]).get_hosts("kube_node")
    )


def _nfs_server():
    """Return the first NFS server from the active Molecule inventory."""
    if "MOLECULE_INVENTORY_FILE" not in os.environ:
        return ""
    hosts = testinfra.utils.ansible_runner.AnsibleRunner(
        os.environ["MOLECULE_INVENTORY_FILE"]
    ).get_hosts("nfss")
    return hosts[0] if hosts else ""


def _expected_public_hostname():
    """Read kube_public_hostname from the active Molecule scenario converge.yml when available."""
    scenario_dir = os.environ.get("MOLECULE_SCENARIO_DIRECTORY", "")
    converge_file = os.path.join(scenario_dir, "converge.yml")
    if os.path.isfile(converge_file):
        with open(converge_file, encoding="utf-8") as fh:
            match = re.search(
                r"""^\s*kube_public_hostname:\s*(?:"([^"]*)"|'([^']*)'|([^\s#]+))""",
                fh.read(),
                re.M,
            )
        if match:
            raw = next((g for g in match.groups() if g is not None), "")
            return re.sub(r"\{\{\s*company_domain\s*\}\}", DOMAIN, raw).strip()
        return ""
    return None


def test_kubernetes_ca_exists(host):
    with host.sudo():
        cmd = host.run(
            "echo '123ADMin' | kinit admin > /dev/null 2>&1 && "
            "ipa ca-find | grep -c ': kubernetes-ca'"
        )
    assert '1' in cmd.stdout


def test_kube_administrators_profile_exists(host):
    with host.sudo():
        cmd = host.run(
            "echo '123ADMin' | kinit admin > /dev/null 2>&1 && "
            "ipa certprofile-find | grep -c ': kubeAdministrators'"
        )
    assert '1' in cmd.stdout


def test_ca_acl_linked_to_kubernetes_ca(host):
    with host.sudo():
        cmd = host.run(
            "echo '123ADMin' | kinit admin > /dev/null 2>&1 && "
            "ipa caacl-show kubernetes-ca-acl | grep -ic 'kubernetes-ca'"
        )
    assert int(cmd.stdout) > 0


def test_front_proxy_ca_profile_and_restricted_acl(host):
    """CA #3 is dedicated to the static front-proxy identity, not wildcard clients."""
    with host.sudo():
        host.run("echo '123ADMin' | kinit admin > /dev/null 2>&1")
        ca = host.run("ipa ca-show kubernetes-front-proxy-ca")
        profile = host.run("ipa certprofile-show kubeFrontProxy")
        acl = host.run("ipa caacl-show kubernetes-front-proxy-ca-acl --all")
        hostname = host.run("hostname -f").stdout.strip()
        profile_tmp = host.run("mktemp --suffix=.cfg")
        assert profile_tmp.rc == 0, f"could not create profile export path: {profile_tmp.stderr}"
        profile_path = profile_tmp.stdout.strip()
        try:
            exported = host.run(
                f"ipa certprofile-show --out {profile_path} kubeFrontProxy >/dev/null"
            )
            profile_config = host.run(f"cat {profile_path}")
        finally:
            host.run(f"rm -f {profile_path}")
    assert ca.rc == 0, f"front-proxy CA is missing: {ca.stderr}"
    assert "kubernetes-front-proxy-ca" in ca.stdout
    assert profile.rc == 0, f"kubeFrontProxy profile is missing: {profile.stderr}"
    assert exported.rc == 0, f"could not export kubeFrontProxy: {exported.stderr}"
    assert (
        "policyset.serverCertSet.1.default.params.name=CN=front-proxy-client, "
        "O=system:kube-front-proxy" in profile_config.stdout
    ), f"kubeFrontProxy has the wrong subject template: {profile_config.stdout}"
    assert acl.rc == 0, f"front-proxy CA ACL is missing: {acl.stderr}"
    acl_lower = acl.stdout.lower()
    assert "user category: all" not in acl_lower
    assert "service category: all" not in acl_lower
    assert "host category: all" not in acl_lower
    assert "kubefrontproxy" in acl_lower
    assert "caipaservicecert" in acl_lower
    assert hostname in acl.stdout, "the master host must have an explicit front-proxy CA grant"
    for worker in _worker_hosts():
        assert worker not in acl.stdout, f"worker {worker} must not receive front-proxy CA access"
    public_hostname = _expected_public_hostname()
    if public_hostname:
        assert f"HTTPS/{public_hostname}" in acl.stdout


def test_api_server_port_is_opened(host):
    with host.sudo():
        command = """firewall-cmd --list-ports --zone=trusted | \
        grep -c '6443/tcp'"""
        cmd = host.run(command)
    assert '1' in cmd.stdout


def test_etcd_port1_is_opened(host):
    with host.sudo():
        command = """firewall-cmd --list-ports --zone=trusted | \
        grep -c '2379/tcp'"""
        cmd = host.run(command)
    assert '1' in cmd.stdout


def test_etcd_port2_is_opened(host):
    with host.sudo():
        command = """firewall-cmd --list-ports --zone=trusted | \
        grep -c '2380/tcp'"""
        cmd = host.run(command)
    assert '1' in cmd.stdout


def test_scheduler_port1_is_opened(host):
    with host.sudo():
        command = """firewall-cmd --list-ports --zone=trusted | \
        grep -c '10250/tcp'"""
        cmd = host.run(command)
    assert '1' in cmd.stdout


def test_kubelet_active(host):
    with host.sudo():
        command = """service kubelet status | \
        grep -c 'active (running)'"""
        cmd = host.run(command)
    assert '1' in cmd.stdout


def test_kubeadm_public_key_exists(host):
    with host.sudo():
        command = """ls -lrt /home/kubecreds | \
        grep -c 'kubeadm.crt'"""
        cmd = host.run(command)
    assert '1' in cmd.stdout


def test_tigera_operator_pods_running(host):
    """Wait for tigera-operator pods to be Running (may take time to pull images)."""
    import time
    command = r"""
    kubectl get pods -n tigera-operator --no-headers -o custom-columns=':status.phase' | \
    grep -c Running"""
    with host.sudo():
        for _ in range(12):
            cmd = host.run(command)
            if int(cmd.stdout) > 0:
                break
            time.sleep(15)
        assert int(cmd.stdout) > 0


# CNI and DNS health tests


def test_coredns_pods_ready(host):
    """Every coredns replica has all containers Ready. coredns is restarted after the calico
    install (kube-install.yml), so allow time for the rollout to settle."""
    import time
    command = "kubectl get pods -n kube-system -l k8s-app=kube-dns -o json"
    with host.sudo():
        total, bad = 0, None
        for _ in range(12):
            cmd = host.run(command)
            if cmd.rc == 0:
                items = json.loads(cmd.stdout).get("items", [])
                total, bad = len(items), _not_ready_names(items)
                if total > 0 and not bad:
                    break
            time.sleep(15)
    assert total > 0, "no coredns pods found in kube-system"
    assert not bad, f"coredns pod(s) not fully ready: {bad}"


def test_cluster_dns_resolves_via_coredns(host):
    """Functional check: querying CoreDNS at the kube-dns ClusterIP resolves the kubernetes
    service — proves DNS is actually serving answers, not just that its pods are up."""
    import time
    command = (
        'dig @$(kubectl get svc -n kube-system kube-dns -o jsonpath="{.spec.clusterIP}") '
        "kubernetes.default.svc.cluster.local +short"
    )
    with host.sudo():
        cmd = None
        for _ in range(12):
            cmd = host.run(command)
            if cmd.rc == 0 and any(re.match(r"\d+\.\d+\.\d+\.\d+", line) for line in cmd.stdout.splitlines()):
                break
            time.sleep(15)
    assert cmd is not None and cmd.rc == 0, f"dig failed: {cmd.stderr if cmd else 'no output'}"
    resolved = [line for line in cmd.stdout.splitlines() if re.match(r"\d+\.\d+\.\d+\.\d+", line)]
    assert resolved, (
        f"kubernetes.default.svc.cluster.local did not resolve via CoreDNS: {cmd.stdout!r}"
    )


def test_coredns_uses_idm_upstream(host):
    """The post-PKI-swap Corefile must forward to IDM, never to a node resolver stub."""
    with host.sudo():
        config = host.run("kubectl get configmap coredns -n kube-system -o json")
        idm = host.run(f"getent ahostsv4 idm.{DOMAIN} | awk 'NR==1 {{print $1}}'")
    assert config.rc == 0, f"cannot read CoreDNS ConfigMap: {config.stderr}"
    assert idm.rc == 0 and idm.stdout.strip(), f"cannot resolve IDM address: {idm.stderr}"
    corefile = json.loads(config.stdout)["data"]["Corefile"]
    assert f"forward . {idm.stdout.strip()}" in corefile
    assert "\\g<1>" not in corefile, "Corefile contains an unexpanded regex backreference"
    assert "forward . /etc/resolv.conf" not in corefile
    assert "forward . 127.0.0.53" not in corefile


def test_coredns_public_dns_resolves_via_coredns(host):
    """A public lookup through the service proves that IDM forwarding works end to end."""
    import time
    command = (
        'dig @$(kubectl get svc -n kube-system kube-dns -o jsonpath="{.spec.clusterIP}") '
        "example.com A +short"
    )
    with host.sudo():
        cmd = None
        for _ in range(12):
            cmd = host.run(command)
            if cmd.rc == 0 and any(
                re.match(r"\d+\.\d+\.\d+\.\d+", line) for line in cmd.stdout.splitlines()
            ):
                break
            time.sleep(15)
    assert cmd is not None and cmd.rc == 0, f"dig failed: {cmd.stderr if cmd else 'no output'}"
    assert any(
        re.match(r"\d+\.\d+\.\d+\.\d+", line) for line in cmd.stdout.splitlines()
    ), f"example.com did not resolve through CoreDNS: {cmd.stdout!r}"


def test_coredns_recovery_is_fingerprint_gated():
    """Static contract for CA/Corefile-triggered recovery and steady-state no-op."""
    role_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
    task_file = os.path.join(role_root, "tasks", "certs", "coredns-ca-recovery.yml")
    with open(task_file, encoding="utf-8") as fh:
        body = fh.read()
    for needle in (
        "coredns_recovery_ca.content | b64decode",
        "coredns_recovery_corefile",
        "coredns_recovery_fingerprint",
        "coredns_recovery_restart_needed",
        "corednsRecovery",
        "when: coredns_recovery_config_changed | bool",
        "when: coredns_recovery_restart_needed | bool",
        "observedGeneration",
        "updatedReplicas",
        "availableReplicas",
        "unavailableReplicas",
        "combine({'Corefile': coredns_recovery_corefile})",
    ):
        assert needle in body, f"CoreDNS recovery must reference {needle!r}"
    assert "hostNetwork:" not in body, "CoreDNS recovery must not enable host networking"
    assert "coredns_recovery_config.resources | default([]) | length > 0" in body
    assert "coredns_recovery_deployment.resources | default([]) | length > 0" in body
    swap_file = os.path.join(role_root, "tasks", "certs", "ipa-pki-swap.yml")
    with open(swap_file, encoding="utf-8") as fh:
        swap = fh.read()
    assert swap.index("calico-ca-recovery.yml") < swap.index("coredns-ca-recovery.yml"), (
        "CoreDNS recovery must run after Calico CA recovery"
    )


def test_calico_pods_ready(host):
    """Core calico workloads (node/typha/kube-controllers) have every container Ready, and the
    calico-node DaemonSet has exactly one Ready pod per inventory node — 3/3 in the parallels
    scenario. No orphan pods, no missing nodes: the data plane is complete.

    Only core workloads are checked: calico-system also hosts non-calico pods in this setup."""
    import time
    if "MOLECULE_INVENTORY_FILE" not in os.environ:
        return  # conftest skips the run when outside molecule
    from testinfra.utils import ansible_runner

    runner = ansible_runner.AnsibleRunner(os.environ["MOLECULE_INVENTORY_FILE"])
    expected_nodes = len(runner.get_hosts("kube_master") + runner.get_hosts("kube_node"))
    pods_command = (
        'kubectl get pods -n calico-system '
        '-l "k8s-app in (calico-node,calico-typha,calico-kube-controllers)" -o json'
    )
    with host.sudo():
        total, bad, node_pods, ready_nodes = 0, None, [], 0
        for _ in range(12):
            cmd = host.run(pods_command)
            if cmd.rc == 0:
                items = json.loads(cmd.stdout).get("items", [])
                total = len(items)
                bad = _not_ready_names(items)
                node_pods = [p for p in items if p["metadata"]["name"].startswith("calico-node-")]
                ready_nodes = sum(1 for p in node_pods if _all_containers_ready(p))
                if total > 0 and not bad and len(node_pods) == expected_nodes and ready_nodes == expected_nodes:
                    break
            time.sleep(15)
    assert total > 0, "no core calico pods found in calico-system"
    assert not bad, f"calico pod(s) not fully ready: {bad}"
    assert len(node_pods) == expected_nodes, (
        f"expected {expected_nodes} calico-node pods, found {len(node_pods)}"
    )
    assert ready_nodes == expected_nodes, (
        f"only {ready_nodes}/{expected_nodes} calico-node pods are Ready"
    )


def test_kubectl_get_nodes_matches_inventory(host):
    """The cluster contains exactly master plus every worker from molecule's inventory —
    so adding a platform is a molecule.yml-only change."""
    if "MOLECULE_INVENTORY_FILE" not in os.environ:
        return  # conftest skips the run when outside molecule
    from testinfra.utils import ansible_runner

    runner = ansible_runner.AnsibleRunner(os.environ["MOLECULE_INVENTORY_FILE"])
    expected = sorted(runner.get_hosts("kube_master") + runner.get_hosts("kube_node"))
    command = "kubectl get nodes --no-headers | awk '{{{print $1}}}'"
    with host.sudo():
        cmd = host.run(command)
        actual = sorted(line for line in cmd.stdout.splitlines() if line.strip())
        assert actual == expected, f"cluster nodes {actual} != inventory hosts {expected}"


def test_admin_cert_issuer_is_kubeclusteradm_ca(host):
    """The cluster-admin client cert is signed by the client CA (CA #2), not the serving CA."""
    with host.sudo():
        cmd = host.run(
            "openssl x509 -in /home/kubecreds/kubeadm.crt -noout -issuer | "
            "grep -ic 'kubeclusteradm'"
        )
    assert int(cmd.stdout) > 0


def test_admin_cert_fullchain_chains_to_ipa_root(host):
    """The admin PEM contains leaf + CA #2 and validates through the IPA root."""
    with host.sudo():
        count = host.run("grep -c 'BEGIN CERTIFICATE' /home/kubecreds/kubeadm.crt")
        verified = host.run(
            "openssl verify -CAfile /etc/ipa/ca.crt "
            "-untrusted /etc/kubernetes/pki/ca.crt.kubeclusteradm /home/kubecreds/kubeadm.crt"
        )
    assert int(count.stdout.strip()) == 2, "kubeadm.crt must contain exactly two certificates"
    assert verified.rc == 0, f"admin fullchain does not validate: {verified.stderr}"


def test_admin_cert_signed_by_kubeclusteradm_ca(host):
    with host.sudo():
        cmd = host.run(
            "openssl x509 -in /home/kubecreds/kubeadm.crt -noout -issuer | "
            "grep -ic 'kubeclusteradm'"
        )
    assert int(cmd.stdout) > 0


def test_client_ca_bundle_is_ca2_then_ca1(host):
    """/etc/kubernetes/pki/ca-bundle.crt is the two-CA bundle consumed by --client-ca-file /
    --root-ca-file: the kubeclusteradm CA (CA #2) first, then the kubernetes-ca CA (CA #1).

    The CAs are distinguished by their certificate subjects (CN=kubeclusteradm /
    CN=kubernetes-ca); both are issued by the IPA root (CN=Certificate Authority), so
    the issuer lines are identical and cannot be used to tell them apart."""
    with host.sudo():
        total = host.run("grep -c 'BEGIN CERTIFICATE' /etc/kubernetes/pki/ca-bundle.crt").stdout
        subjects = host.run(
            "openssl crl2pkcs7 -nocrl -certfile /etc/kubernetes/pki/ca-bundle.crt | "
            "openssl pkcs7 -print_certs -noout | grep '^subject='"
        )
    assert int(total) == 2, f"ca-bundle.crt must hold exactly 2 certs, found {total}"
    lines = subjects.stdout.splitlines()
    assert len(lines) == 2, f"expected 2 subject lines, got {lines!r}"
    assert 'kubeclusteradm' in lines[0], (
        f"first cert in bundle must be the kubeclusteradm CA (CA #2): {lines!r}"
    )
    assert 'kubernetes-ca' in lines[1], (
        f"second cert in bundle must be the kubernetes-ca CA (CA #1): {lines!r}"
    )


def test_kubeconfig_certificate_authority_is_kubernetes_ca(host):
    with host.sudo():
        cmd = host.run(
            "grep -c 'certificate-authority: /etc/kubernetes/pki/ca.crt' "
            "/etc/kubernetes/admin.conf"
        )
    assert int(cmd.stdout) > 0


def test_kubeconfig_client_certificate_is_ipa_signed(host):
    with host.sudo():
        cmd = host.run(
            "grep -c 'client-certificate: /home/kubecreds/kubeadm.crt' "
            "/etc/kubernetes/admin.conf"
        )
    assert int(cmd.stdout) > 0


def test_control_plane_kubeconfigs_are_private(host):
    paths = (
        "/etc/kubernetes/admin.conf",
        "/etc/kubernetes/controller-manager.conf",
        "/etc/kubernetes/scheduler.conf",
    )
    with host.sudo():
        for path in paths:
            cfg = host.file(path)
            assert cfg.is_file, f"{path} must exist"
            assert cfg.user == "root", f"{path} must be owned by root"
            assert cfg.group == "root", f"{path} must belong to root"
            assert cfg.mode == 0o600, f"{path} must have mode 0600, got {cfg.mode:o}"

    with host.sudo("nobody"):
        identity = host.run("id -u")
        assert identity.rc == 0 and identity.stdout.strip() not in ("", "0"), (
            f"could not verify unprivileged identity: {identity.stderr}"
        )
        for path in paths:
            readable = host.run("test -r %s", path)
            assert readable.rc == 1, f"{path} is readable by an unprivileged user"


def test_external_consumer_kubeconfig(host):
    """When the public endpoint is enabled, its portable kubeconfig is private and complete."""
    expected_host = _expected_public_hostname()
    target_host = expected_host or f"platform.{DOMAIN}"
    path = f"/home/kubecreds/{target_host}.kubeconfig"
    with host.sudo():
        cfg = host.file(path)
        exists = cfg.exists
        if expected_host == "":
            assert not exists, f"{path} must not be created when kube_public_hostname is disabled"
            return
        if expected_host is None and not exists:
            return
        assert exists, f"expected portable consumer kubeconfig {path} was not generated"
        assert cfg.mode == 0o600, f"{path} must have mode 0600, got {cfg.mode:o}"
        content = cfg.content.decode()
        admin = host.file("/etc/kubernetes/admin.conf").content.decode()
    assert f"server: https://{target_host}" in content
    cert_match = re.search(r"client-certificate-data:\s*(\S+)", content)
    key_match = re.search(r"client-key-data:\s*(\S+)", content)
    assert cert_match and key_match, "consumer kubeconfig must embed admin credentials"
    cert_pem = base64.b64decode(cert_match.group(1)).decode()
    key_pem = base64.b64decode(key_match.group(1)).decode()
    assert cert_pem.count("BEGIN CERTIFICATE") == 2
    assert "PRIVATE KEY" in key_pem
    ca_match = re.search(r"certificate-authority-data:\s*(\S+)", content)
    if ca_match:
        ca_pem = base64.b64decode(ca_match.group(1)).decode()
        assert ca_pem.count("BEGIN CERTIFICATE") >= 2
    assert f"server: https://master.{DOMAIN}:6443" in admin


def test_kubectl_get_nodes_with_ipa_credentials(host):
    with host.sudo():
        cmd = host.run("kubectl get nodes --no-headers | wc -l")
    assert int(cmd.stdout) >= 1


def test_node_ready_via_master_admin_conf(host):
    """V2 end-state: master's admin.conf (post pki-swap, trusting the IPA CA) sees every
    worker node as Ready. Proves admin.conf is patched + API up + all nodes registered —
    the exact path the converge-time verification relies on."""
    import time

    workers = _worker_hosts()
    assert workers, "no kube_node hosts found in molecule inventory"
    command_tmpl = (
        "kubectl get node {worker} --kubeconfig /etc/kubernetes/admin.conf "
        "-o jsonpath='{{.status.conditions[?(@.type==\"Ready\")].status}}'"
    )
    with host.sudo():
        statuses = {}
        for _ in range(24):
            statuses = {
                worker: 'True' in host.run(command_tmpl.format(worker=worker)).stdout
                for worker in workers
            }
            if all(statuses.values()):
                break
            time.sleep(15)
        assert all(statuses.values()), (
            f"not all worker nodes Ready via master admin.conf (got {statuses!r})"
        )


# IPA PKI bootstrap tests


def test_ca_crt_exists_at_pki_path(host):
    f = host.file("/etc/kubernetes/pki/ca.crt")
    assert f.exists
    assert f.is_file


def test_apiserver_crt_and_key_exist_in_pki(host):
    assert host.file("/etc/kubernetes/pki/apiserver.crt").exists
    assert host.file("/etc/kubernetes/pki/apiserver.key").exists


def test_front_proxy_client_crt_and_key_exist_in_pki(host):
    assert host.file("/etc/kubernetes/pki/front-proxy-client.crt").exists
    assert host.file("/etc/kubernetes/pki/front-proxy-client.key").exists


def test_apiserver_kubelet_client_crt_exists_in_pki(host):
    assert host.file("/etc/kubernetes/pki/apiserver-kubelet-client.crt").exists


def test_sa_key_exists_in_pki(host):
    assert host.file("/etc/kubernetes/pki/sa.key").exists


def test_kubeadm_self_signed_ca_retired_from_master(host):
    """Design D5: after the swap no kubeadm self-signed CA artifact may remain on the
    master — no retained cert, no private key, no transient gate anchor. The anchor is
    a run-scoped tempfile (prefix kube-api-gate-anchor-), so the residue check is
    prefix-based rather than pinned to a fixed name."""
    assert not host.file("/etc/kubernetes/pki/ca.crt.kubeadm").exists
    assert not host.file("/etc/kubernetes/pki/ca.key").exists
    assert not host.file("/etc/kubernetes/pki/front-proxy-ca.key").exists
    assert not host.file("/etc/kubernetes/pki/apiserver.leaf.crt").exists
    with host.sudo():
        anchor = host.run("ls -A /tmp | grep '^kube-api-gate-anchor-' || true")
    assert anchor.stdout.strip() == "", (
        "transient gate anchor residue in /tmp: " + anchor.stdout
    )


def test_kcm_cluster_signing_flags_emptied(host):
    """KCM must not carry any cluster-signing certificate/key path (kubeadm CSR signers
    disabled): both flags present with empty values, no kubeadm ca.crt/ca.key reference."""
    with host.sudo():
        cmd = host.run(
            "grep -E -- '--cluster-signing-(cert|key)-file=.+' "
            "/etc/kubernetes/manifests/kube-controller-manager.yaml || true"
        )
    assert cmd.stdout.strip() == "", (
        "KCM cluster-signing flags must be emptied, found: " + cmd.stdout
    )
    with host.sudo():
        cert_flag = host.run(
            "grep -c -- '--cluster-signing-cert-file=' "
            "/etc/kubernetes/manifests/kube-controller-manager.yaml"
        )
        key_flag = host.run(
            "grep -c -- '--cluster-signing-key-file=' "
            "/etc/kubernetes/manifests/kube-controller-manager.yaml"
        )
    assert int(cert_flag.stdout) >= 1, "--cluster-signing-cert-file= flag missing"
    assert int(key_flag.stdout) >= 1, "--cluster-signing-key-file= flag missing"


def test_kubeadm_config_matches_static_pod_pki_flags(host):
    """Both kubeadm extraArgs representations must reflect the swapped static pods."""
    script = r'''
import json
import subprocess
import yaml


def load_yaml(path):
    with open(path) as stream:
        return yaml.safe_load(stream)


def extra_args_map(extra_args):
    if isinstance(extra_args, dict):
        return extra_args
    return {entry["name"]: entry.get("value", "") for entry in extra_args or []}


def manifest_flags(path):
    manifest = load_yaml(path)
    command = manifest["spec"]["containers"][0]["command"]
    return {
        argument[2:].split("=", 1)[0]: argument.split("=", 1)[1]
        for argument in command
        if argument.startswith("--") and "=" in argument
    }


configmap = json.loads(subprocess.check_output([
    "kubectl", "get", "configmap", "kubeadm-config",
    "-n", "kube-system", "-o", "json",
]))
cluster = yaml.safe_load(configmap["data"]["ClusterConfiguration"])
expected_extra_args_type = (
    list if cluster.get("apiVersion") == "kubeadm.k8s.io/v1beta4" else dict
)
for component in ("apiServer", "controllerManager"):
    extra_args = cluster.get(component, {}).get("extraArgs", {})
    assert isinstance(extra_args, expected_extra_args_type), (
        f"{component}.extraArgs has the wrong shape for {cluster.get('apiVersion')}: "
        f"expected {expected_extra_args_type.__name__}, got {type(extra_args).__name__}"
    )
api_manifest = manifest_flags("/etc/kubernetes/manifests/kube-apiserver.yaml")
cm_manifest = manifest_flags("/etc/kubernetes/manifests/kube-controller-manager.yaml")
api_config = extra_args_map(cluster.get("apiServer", {}).get("extraArgs", {}))
cm_config = extra_args_map(cluster.get("controllerManager", {}).get("extraArgs", {}))
for component, configured, manifest, flags in (
    ("apiServer", api_config, api_manifest,
     ("client-ca-file", "requestheader-client-ca-file", "requestheader-allowed-names")),
    ("controllerManager", cm_config, cm_manifest,
     ("root-ca-file", "client-ca-file", "cluster-signing-cert-file", "cluster-signing-key-file")),
):
    for flag in flags:
        assert flag in manifest, f"{component} static pod is missing --{flag}"
        assert configured.get(flag) == manifest[flag], (
            f"{component} ConfigMap --{flag}={configured.get(flag)!r} "
            f"does not match static pod --{flag}={manifest[flag]!r}"
        )
print("kubeadm-config PKI flags match static pods")
'''
    with host.sudo():
        encoded_script = base64.b64encode(script.encode()).decode()
        cmd = host.run(f"echo {encoded_script} | base64 -d | python3")
    assert cmd.rc == 0, f"kubeadm-config/static-pod drift: {cmd.stdout}\n{cmd.stderr}"


def test_apiserver_crt_signed_by_kubernetes_ca(host):
    with host.sudo():
        cmd = host.run(
            "openssl x509 -in /etc/kubernetes/pki/apiserver.crt -noout -issuer | "
            "grep -ic 'kubernetes-ca'"
        )
    assert int(cmd.stdout) > 0


def test_apiserver_cert_contains_required_dns_sans(host):
    """The serving leaf carries every DNS identity required by the role."""
    with host.sudo():
        hostname = host.run("hostname -f").stdout.strip()
        cmd = host.run(
            "openssl x509 -in /etc/kubernetes/pki/apiserver.crt -noout -ext subjectAltName"
        )
    expected = {
        f"DNS:{hostname}",
        f"DNS:kubernetes-svc.{DOMAIN}",
        f"DNS:kubernetes-master.{DOMAIN}",
    }
    public_hostname = _expected_public_hostname()
    if public_hostname:
        expected.add(f"DNS:{public_hostname}")
    missing = sorted(name for name in expected if name not in cmd.stdout)
    assert not missing, f"apiserver.crt is missing required SANs: {missing}"


def test_apiserver_fullchain_validates_against_ipa_root(host):
    """The API presents leaf + intermediate and validates with only the IPA root."""
    with host.sudo():
        count = host.run("grep -c 'BEGIN CERTIFICATE' /etc/kubernetes/pki/apiserver.crt")
        handshake = host.run(
            f"timeout 15 openssl s_client -connect master.{DOMAIN}:6443 "
            "-CAfile /etc/ipa/ca.crt -verify_return_error -verify_hostname "
            f"master.{DOMAIN} -brief </dev/null"
        )
    assert int(count.stdout.strip()) == 2, "apiserver.crt must contain exactly two certificates"
    assert handshake.rc == 0, f"API TLS chain did not validate against /etc/ipa/ca.crt: {handshake.stderr}"


def test_apiserver_kubelet_client_crt_signed_by_kubeclusteradm_ca(host):
    """Client cert: signed by the client CA (CA #2), not the serving CA."""
    with host.sudo():
        cmd = host.run(
            "openssl x509 -in /etc/kubernetes/pki/apiserver-kubelet-client.crt -noout -issuer | "
            "grep -ic 'kubeclusteradm'"
        )
    assert int(cmd.stdout) > 0


def test_front_proxy_client_crt_signed_by_front_proxy_ca(host):
    """The authenticating proxy identity is isolated on dedicated CA #3."""
    with host.sudo():
        issuer = host.run(
            "openssl x509 -in /etc/kubernetes/pki/front-proxy-client.crt -noout -issuer"
        )
        subject = host.run(
            "openssl x509 -in /etc/kubernetes/pki/front-proxy-client.crt -noout -subject -nameopt RFC2253"
        )
        verified = host.run(
            "openssl verify -CAfile /etc/kubernetes/pki/front-proxy-ca.crt "
            "/etc/kubernetes/pki/front-proxy-client.crt"
        )
    assert "kubernetes-front-proxy-ca" in issuer.stdout
    assert "CN=front-proxy-client" in subject.stdout
    assert verified.rc == 0, f"front-proxy certificate does not validate against CA #3: {verified.stderr}"


def test_cm_scheduler_cert_signed_by_kubeclusteradm_ca(host):
    """Controller-manager and scheduler client certs: signed by the client CA (CA #2), not the serving CA."""
    for service in ("controller-manager", "scheduler"):
        with host.sudo():
            cmd = host.run(
                f"openssl x509 -in /etc/kubernetes/pki/{service}-client.crt -noout -issuer | "
                f"grep -ic 'kubeclusteradm'"
            )
        assert int(cmd.stdout) > 0, (
            f"{service} client cert must be signed by the kubeclusteradm CA"
        )


def test_cm_scheduler_identity_preserved(host):
    """Re-issued client certs keep their CN and O so the API server still authenticates the pods."""
    expected = {
        "controller-manager": ("CN=system:kube-controller-manager", "O=system:masters"),
        "scheduler": ("CN=system:kube-scheduler", "O=system:masters"),
    }
    for service, (cn, org) in expected.items():
        with host.sudo():
            cmd = host.run(
                f"openssl x509 -in /etc/kubernetes/pki/{service}-client.crt "
                f"-noout -subject -nameopt RFC2253"
            )
        assert cn in cmd.stdout, (
            f"{service} client cert must retain {cn}: {cmd.stdout!r}"
        )
        assert org in cmd.stdout, (
            f"{service} client cert must retain {org}: {cmd.stdout!r}"
        )


def test_kubernetes_ca_signed_by_ipa_root_ca(host):
    """Verify kubernetes-ca chains back to the IPA root CA.

    On an IPA client, /etc/ipa/ca.crt is installed by the enrollment process
    and contains the IPA Dogtag CA certificates (root + any intermediates).
    We use that instead of fetching over HTTP — port 8443 may not be reachable
    from inside the VM network.
    """
    ipa_ca = host.file("/etc/ipa/ca.crt")
    assert ipa_ca.exists, "/etc/ipa/ca.crt should exist on an IPA client"
    with host.sudo():
        cmd = host.run(
            "openssl verify -CAfile /etc/ipa/ca.crt /etc/kubernetes/pki/ca.crt"
        )
    assert 'OK' in cmd.stdout


def test_controller_manager_conf_references_ipa_ca(host):
    with host.sudo():
        cfg = host.file("/etc/kubernetes/controller-manager.conf")
        assert cfg.exists
        assert "certificate-authority: /etc/kubernetes/pki/ca.crt" in cfg.content.decode()


def test_scheduler_conf_embeds_ipa_ca(host):
    # The scheduler's static pod does not mount /etc/kubernetes/pki, so a file reference to
    # ca.crt would crash it at boot ("unable to read certificate-authority"); its kubeconfig
    # must carry the IPA CA embedded instead.
    with host.sudo():
        cfg = host.file("/etc/kubernetes/scheduler.conf")
        assert cfg.exists
        match = re.search(r"certificate-authority-data:\s*(\S+)", cfg.content.decode())
        assert match, "scheduler.conf must embed certificate-authority-data (static pod lacks pki mount)"
        embedded = base64.b64decode(match.group(1)).decode().strip()
        ca_crt = host.file("/etc/kubernetes/pki/ca.crt").content.decode().strip()
    assert embedded == ca_crt, "embedded CA must match /etc/kubernetes/pki/ca.crt (IPA CA)"


def test_kubeadm_init_succeeded_clean_pki(host):
    with host.sudo():
        cmd = host.run("kubectl cluster-info | grep -c 'Kubernetes control plane'")
    assert int(cmd.stdout) > 0


def test_api_server_static_pod_running_after_swap(host):
    with host.sudo():
        cmd = host.run(
            "crictl ps --name kube-apiserver --state RUNNING | "
            "grep -c kube-apiserver"
        )
    assert int(cmd.stdout) > 0


# Unattended certificate renewal tests


def test_cert_renewal_script_installed(host):
    f = host.file("/usr/local/sbin/kube-cert-renew.sh")
    assert f.exists
    assert f.is_file


def test_cert_renewal_timer_enabled_and_active(host):
    with host.sudo():
        enabled = host.run("systemctl is-enabled kube-cert-renew.timer").stdout
        active = host.run("systemctl is-active kube-cert-renew.timer").stdout
    assert 'enabled' in enabled
    assert 'active' in active


def test_kubeclusteradm_keytab_installed(host):
    """The user keytab used to renew the cluster-admin client certificate without a password."""
    with host.sudo():
        f = host.file("/home/kubecreds/kubeclusteradm.keytab")
        assert f.exists
        cmd = host.run("klist -kt /home/kubecreds/kubeclusteradm.keytab | grep -c kubeclusteradm")
    assert int(cmd.stdout) > 0


def test_master_host_in_it_specialist_role(host):
    """Write access on the apiserver SAN principals comes from this role grant.

    `ipa role-show` without --all does not list members; --all is required to see
    the `Member hosts:` attribute (same as caacl-show in test_ca_acl_grants_all_kube_hosts).

    The grep pattern must use double quotes: testinfra wraps the whole command in
    another single-quoted layer for `sudo /bin/sh -c`, so single-quoted
    `'$(hostname)'` would reach the inner shell unexpanded and match literally."""
    with host.sudo():
        cmd = host.run(
            "echo '123ADMin' | kinit admin > /dev/null 2>&1 && "
            "ipa role-show --all 'IT Specialist' | grep -c \"Member hosts:.*$(hostname)\""
        )
    assert int(cmd.stdout) > 0


def test_ca_acl_grants_all_kube_hosts(host):
    """Spec scenario 'CA ACL permits each principal type': after convergence the CA ACL grants
    every kube host — renewal authenticates as the host principal, which `user category: all`
    does not cover (without these grants forced renewal is denied by the ACL)."""
    if "MOLECULE_INVENTORY_FILE" not in os.environ:
        return  # conftest skips the run when outside molecule
    from testinfra.utils import ansible_runner

    runner = ansible_runner.AnsibleRunner(os.environ["MOLECULE_INVENTORY_FILE"])
    expected = sorted(runner.get_hosts("kube_master") + runner.get_hosts("kube_node"))
    with host.sudo():
        host.run("echo '123ADMin' | kinit admin > /dev/null 2>&1")
        # Both CAs need host grants: renewal authenticates as the host principal against
        # whichever CA issued the cert (serving cert -> CA #1, client certs -> CA #2).
        for acl in ("kubernetes-ca-acl", "kubeclusteradm-acl"):
            cmd = host.run(f"ipa caacl-show {acl} --all")
            # `ipa caacl-show --all` lists granted hosts under a `Hosts:` attribute (not "Member hosts:").
            member_lines = [line for line in cmd.stdout.splitlines() if "Hosts:" in line]
            members_blob = " ".join(member_lines)
            missing = [h for h in expected if h not in members_blob]
            assert not missing, f"{acl} is missing host grants: {missing}"


def test_cert_renewal_noop_tick_does_not_churn(host):
    """A tick with nothing eligible must not rewrite certs or restart services (no-churn)."""
    serial_cmd = "openssl x509 -in /etc/kubernetes/pki/apiserver.crt -noout -serial"
    enter_cmd = "systemctl show kubelet -p ActiveEnterTimestamp"
    external_cmd = f"sha256sum /home/kubecreds/platform.{DOMAIN}.kubeconfig 2>/dev/null || true"
    with host.sudo():
        serial_before = host.run(serial_cmd).stdout
        enter_before = host.run(enter_cmd).stdout
        external_before = host.run(external_cmd).stdout
        cmd = host.run("RENEW_THRESHOLD_DAYS=1 /usr/local/sbin/kube-cert-renew.sh")
        assert cmd.rc == 0, f"renewal script failed: {cmd.stderr}"
        serial_after = host.run(serial_cmd).stdout
        enter_after = host.run(enter_cmd).stdout
        external_after = host.run(external_cmd).stdout
    assert serial_before == serial_after, "no-op tick must not rewrite the apiserver cert"
    assert enter_before == enter_after, "no-op tick must not restart services"
    assert external_before == external_after, "no-op tick must not rewrite the external kubeconfig"


def test_forced_cert_renewal_preserves_fullchains_and_sans(host):
    """Forced eligibility must not regress fullchain PEMs or drop configured SANs."""
    import time

    with host.sudo():
        cmd = host.run("RENEW_THRESHOLD_DAYS=100000 /usr/local/sbin/kube-cert-renew.sh")
        assert cmd.rc == 0, f"forced renewal failed: {cmd.stderr}"
        api_count = host.run("grep -c 'BEGIN CERTIFICATE' /etc/kubernetes/pki/apiserver.crt").stdout
        admin_count = host.run("grep -c 'BEGIN CERTIFICATE' /home/kubecreds/kubeadm.crt").stdout
        sans = host.run(
            "openssl x509 -in /etc/kubernetes/pki/apiserver.crt -noout -ext subjectAltName"
        ).stdout
        front_issuer = host.run(
            "openssl x509 -in /etc/kubernetes/pki/front-proxy-client.crt -noout -issuer"
        ).stdout
        cm_embedded = host.run(
            "grep -c 'client-certificate-data:' /etc/kubernetes/controller-manager.conf"
        ).stdout
        scheduler_embedded = host.run(
            "grep -c 'client-certificate-data:' /etc/kubernetes/scheduler.conf"
        ).stdout
        admin_reference = host.run(
            "grep -c 'client-certificate: /home/kubecreds/kubeadm.crt' /etc/kubernetes/admin.conf"
        ).stdout
        admin_embedded = host.run(
            "grep -c 'client-certificate-data:' /etc/kubernetes/admin.conf || true"
        ).stdout
    assert int(api_count.strip()) == 2, "renewal must preserve the apiserver fullchain"
    assert int(admin_count.strip()) == 2, "renewal must preserve the admin fullchain"
    assert f"DNS:kubernetes-svc.{DOMAIN}" in sans
    assert "kubernetes-front-proxy-ca" in front_issuer
    assert int(cm_embedded.strip()) >= 1, "renewal must keep controller-manager credentials embedded"
    assert int(scheduler_embedded.strip()) >= 1, "renewal must keep scheduler credentials embedded"
    assert int(admin_reference.strip()) == 1, "admin.conf must reference the renewed fullchain"
    assert int(admin_embedded.strip()) == 0, "admin.conf must not retain stale embedded credentials"
    expected_host = _expected_public_hostname()
    target_host = expected_host or f"platform.{DOMAIN}"
    ext_path = f"/home/kubecreds/{target_host}.kubeconfig"
    with host.sudo():
        ext_exists = host.file(ext_path).exists
    if expected_host:
        assert ext_exists, f"expected {ext_path} to exist during forced renewal"
    if ext_exists:
        assert f"DNS:{target_host}" in sans
        with host.sudo():
            external = host.file(ext_path).content.decode()
            admin_fullchain_b64 = base64.b64encode(
                host.file("/home/kubecreds/kubeadm.crt").content
            ).decode()
            ca_bundle_b64 = base64.b64encode(
                b"".join((
                    host.file("/etc/kubernetes/pki/ca.crt").content,
                    host.file("/etc/ipa/ca.crt").content,
                ))
            ).decode()
        cert_match = re.search(r"client-certificate-data:\s*(\S+)", external)
        ca_match = re.search(r"certificate-authority-data:\s*(\S+)", external)
        assert cert_match and cert_match.group(1) == admin_fullchain_b64, (
            "external kubeconfig must embed the renewed admin fullchain"
        )
        assert ca_match and ca_match.group(1) == ca_bundle_b64, (
            "external kubeconfig and renewal script must use the same raw CA bundle"
        )
    with host.sudo():
        for _ in range(24):
            ready = host.run("kubectl get nodes --no-headers")
            if ready.rc == 0:
                break
            time.sleep(5)
    assert ready.rc == 0, f"API did not recover after forced renewal: {ready.stderr}"


def test_pv_has_nfs_volume_source(host):
    """Wait for PV to exist and be accessible before checking volume source."""
    import time
    command = r'''
    kubectl get pv -o json | python3 -c 'import sys, json; data=json.load(sys.stdin); pvs=[p for p in data["items"] if "artefactrepo-pv" in p["metadata"]["name"]]; print(json.dumps(pvs))'
    '''
    with host.sudo():
        import json
        pvs = []
        for _ in range(12):
            cmd = host.run(command)
            try:
                stdout = cmd.stdout.strip()
                if stdout and stdout != '[]':
                    pvs = json.loads(stdout)
                    if len(pvs) > 0:
                        break
            except (json.JSONDecodeError, KeyError):
                pass
            time.sleep(5)
        assert len(pvs) > 0, "No PV found with artefactrepo-pv"
        pv = pvs[0]
        assert 'nfs' in pv['spec'], "PV should have nfs volume source"
        assert 'server' in pv['spec']['nfs'], "PV should have nfs.server"
        assert 'path' in pv['spec']['nfs'], "PV should have nfs.path"
        assert pv['spec']['nfs']['path'] == '/artefactrepo-pv/pv-subtree', (
            "PV must use the network-only CephFS pseudo-path and requested subtree"
        )


def test_pv_nfs_directory_modes_respect_root_squash(host):
    """Do not chmod squashed export roots or reconcile existing subtrees."""
    role_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
    task_file = os.path.join(role_root, "tasks", "persistent-volume.yml")
    with open(task_file, encoding="utf-8") as fh:
        tasks = yaml.safe_load(fh)
    tasks_by_name = {task["name"]: task for task in tasks}

    mount_stat = tasks_by_name[
        "Persistent-volume | inspect network-only subtree mount directory"
    ]["ansible.builtin.stat"]
    assert mount_stat["path"] == "{{ nfs_mountpoint.local }}"

    mount_dir = tasks_by_name[
        "Persistent-volume | create network-only subtree mount directory"
    ]
    assert mount_dir["ansible.builtin.file"]["mode"] == "0755"
    assert "not network_only_mount_directory.stat.exists" in mount_dir["when"]

    subtree = tasks_by_name[
        "Persistent-volume | create requested subtree through network-only mount"
    ]
    assert subtree["ansible.builtin.file"]["mode"] == "0755"
    assert "not requested_subtree.stat.exists" in subtree["when"]


def test_pv_subtree_uses_network_only_mount(host):
    """The subtree provisioning mount must not acquire Kerberos credentials."""
    with host.sudo():
        cmd = host.run(
            "test -d /mnt/shared-pv/pv-subtree && "
            "findmnt -n -o SOURCE,OPTIONS --target /mnt/shared-pv/pv-subtree"
        )
    assert cmd.exit_status == 0, cmd.stderr
    expected_server = _nfs_server()
    assert expected_server, "No NFS server found in Molecule inventory"
    assert f"{expected_server}:/artefactrepo-pv" in cmd.stdout
    mount_fields = cmd.stdout.strip().split()
    assert len(mount_fields) >= 2, cmd.stdout
    mount_options = mount_fields[-1].split(",")
    security_options = [
        option for option in mount_options if option.startswith("sec=")
    ]
    assert "sec=sys" in mount_options, cmd.stdout
    assert all(option == "sec=sys" for option in security_options), (
        f"Provisioning mount must be AUTH_SYS-only: {cmd.stdout}"
    )


def test_volume_is_create(host):
    """Wait for PV to transition from Pending to Available."""
    import time
    command = r"""
    kubectl get pv | \
    egrep -c 'nfs.*artefactrepo-pv.*RWX.*Available.*nfs-storage'"""
    with host.sudo():
        for _ in range(130):
            cmd = host.run(command)
            if int(cmd.stdout) > 0:
                break
            time.sleep(5)
        assert int(cmd.stdout) > 0


def test_native_pv_mount_is_network_only(host):
    """Consume the PV through a temporary pod and verify AUTH_SYS behavior."""
    import time

    suffix = uuid.uuid4().hex
    pvc_name = f"nfs-pv-smoke-{suffix}"
    pod_name = f"nfs-pv-smoke-{suffix}"
    pv_name = "nfs-artefactrepo-pv-pv-subtree"
    kubeconfig = "/etc/kubernetes/admin.conf"
    with host.sudo():
        image_cmd = host.run(
            f"kubectl --kubeconfig={kubeconfig} "
            "get pods -n calico-system -l k8s-app=calico-node "
            "-o jsonpath='{.items[0].spec.containers[0].image}'"
        )
    assert image_cmd.rc == 0, image_cmd.stderr
    image = image_cmd.stdout.strip()
    assert image, "No calico-node image available for the PV smoke test"
    manifest = f"""apiVersion: v1
kind: PersistentVolumeClaim
metadata:
  name: {pvc_name}
  namespace: default
spec:
  accessModes:
    - ReadWriteMany
  resources:
    requests:
      storage: 1Gi
  storageClassName: nfs-storage
  volumeName: {pv_name}
---
apiVersion: v1
kind: Pod
metadata:
  name: {pod_name}
  namespace: default
spec:
  restartPolicy: Never
  containers:
    - name: writer
      image: {image}
      imagePullPolicy: IfNotPresent
      command: ["sh", "-c", "while true; do sleep 3600; done"]
      volumeMounts:
        - name: data
          mountPath: /data
  volumes:
    - name: data
      persistentVolumeClaim:
        claimName: {pvc_name}
"""
    with host.sudo():
        try:
            applied = host.run(
                f"kubectl --kubeconfig={kubeconfig} apply -f - <<'EOF'\n"
                f"{manifest}EOF\n"
            )
            assert applied.rc == 0, applied.stderr
            pod = None
            statuses = []
            for _ in range(60):
                current = host.run(
                    f"kubectl --kubeconfig={kubeconfig} "
                    f"get pod {pod_name} -n default -o json"
                )
                if current.rc == 0:
                    pod = json.loads(current.stdout)
                    statuses = pod.get("status", {}).get("containerStatuses", [])
                    phase_ready = (
                        pod.get("status", {}).get("phase") == "Running"
                    )
                    containers_ready = statuses and all(
                        status.get("ready") for status in statuses
                    )
                    if phase_ready and containers_ready:
                        break
                time.sleep(5)
            assert pod is not None, "PV smoke pod was not created"
            assert pod.get("status", {}).get("phase") == "Running", (
                f"PV smoke pod did not start: {pod.get('status', {})}"
            )
            assert statuses and all(status.get("ready") for status in statuses), (
                f"PV smoke pod containers are not ready: {statuses}"
            )
            mount = host.run(
                f"kubectl --kubeconfig={kubeconfig} "
                f"exec {pod_name} -n default -- cat /proc/mounts"
            )
            assert mount.rc == 0, mount.stderr
            mount_lines = [
                line
                for line in mount.stdout.splitlines()
                if ":/artefactrepo-pv/pv-subtree" in line
            ]
            assert len(mount_lines) == 1, mount.stdout
            mount_fields = mount_lines[0].split()
            assert len(mount_fields) >= 4, mount_lines[0]
            mount_options = mount_fields[3].split(",")
            security_options = [
                option
                for option in mount_options
                if option.startswith("sec=")
            ]
            # An omitted sec option is NFS's default AUTH_SYS. Any explicit
            # security option must be sys; Kerberos variants are forbidden.
            assert all(option == "sec=sys" for option in security_options), (
                f"PV mount must use AUTH_SYS: {mount_lines[0]}"
            )
            payload = "native-pv-network-only"
            payload_file = f"/data/nfs-smoke-{suffix}"
            written = host.run(
                f"kubectl --kubeconfig={kubeconfig} "
                f"exec {pod_name} -n default -- sh -c "
                f"'trap \"rm -f {payload_file}\" EXIT; "
                f"printf %s {payload} > {payload_file} && "
                f"cat {payload_file}'"
            )
            assert written.rc == 0, written.stderr
            assert payload in written.stdout
        finally:
            pod_delete = host.run(
                f"kubectl --kubeconfig={kubeconfig} "
                f"delete pod {pod_name} -n default "
                "--ignore-not-found=true --wait=true"
            )
            pvc_delete = host.run(
                f"kubectl --kubeconfig={kubeconfig} "
                f"delete pvc {pvc_name} -n default "
                "--ignore-not-found=true --wait=true"
            )
            pv_delete = host.run(
                f"kubectl --kubeconfig={kubeconfig} "
                f"delete pv {pv_name} --ignore-not-found=true --wait=true"
            )
            restored = host.run(
                f"kubectl --kubeconfig={kubeconfig} "
                "apply -f /run/kube-nfs-pv/pv.yml"
            )
            assert pod_delete.rc == 0, pod_delete.stderr
            assert pvc_delete.rc == 0, pvc_delete.stderr
            assert pv_delete.rc == 0, pv_delete.stderr
            assert restored.rc == 0, restored.stderr


def test_coredns_restart_is_load_tolerant():
    """The coredns restart must survive transient API-server 5xx during calico bring-up
    (Travis kvm build #107: a 504 from the just-initialized API server killed the master
    chain, which starved the node join profile gate). Contract pinned here: the patch apply
    is idempotent with wait:false + until/retries/failed_when:false, the rollout wait polls
    via k8s_info gated on observedGeneration (so it waits for the RESTARTED rollout), and
    both loops end in a named fail that attributes upstream cause. Static file check; fails
    if the hardening is reverted to the bare wait:true form."""
    role_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
    task_file = os.path.join(role_root, "tasks", "kube-install.yml")
    with open(task_file, encoding="utf-8") as fh:
        body = fh.read()
    start = body.index("Restarts coredns after calico installation")
    end = body.index("download calicoctl")
    block = body[start:end]
    assert "wait: false" in block, "k8s apply must not use module wait:true (504-prone)"
    assert "wait: true" not in block, "module wait:true reintroduced"
    assert "k8s_info" in block, "rollout wait must poll via k8s_info"
    for needle in (
        "until:",
        "retries:",
        "failed_when: false",
        "observedGeneration",
        "readyReplicas",
        "coredns restart annotation could not be applied",
        "never reported a complete restarted rollout",
        "state.waiting.reason",
    ):
        assert needle in block, f"coredns restart block must reference {needle!r}"
    # Regression pin (the #108 bug class, same module): the pod-evidence query inside
    # this block must use the plural label_selectors param — the singular form raises
    # "Unsupported parameters" and would hard-fail the task when reached.
    assert "label_selectors:" in block, "coredns pod-evidence query must use plural label_selectors"
    for banned in ("label_selector:", "field_selector:", "all_namespaces:"):
        assert banned not in block, (
            f"coredns restart block must use plural selector params; {banned!r} is "
            "unsupported by the pinned kubernetes.core")


def test_calico_node_gate_precedes_coredns_restart():
    """The coredns restart must be preceded by a gate on THIS node's calico-node pod
    being Ready (Travis kvm build #108: the tcharl.kubernetes role applies the Tigera
    Installation and returns without waiting for calico-node; on cold CI runners the
    image pull took >8 min, CNI never initialized, and all 24 coredns rollout polls
    observed unavailableReplicas: 3 until KCM declared ProgressDeadlineExceeded).
    Contract pinned here: a k8s_info poll on label k8s-app=calico-node with the
    PLURAL selector params (label_selectors/field_selectors — the pinned
    kubernetes.core rejects the singular label_selector/field_selector and
    all_namespaces outright, and failed_when:false used to swallow that arg error,
    leaving the gate polling an empty list: #108 post-mortem) scoped to
    namespace: calico-system, with spec.nodeName=<this host>,
    until/retries/failed_when:false on configurable budget vars, and a named fail
    carrying pod/phases/container-state/query-error evidence — and it must sit
    BEFORE the coredns restart task. Static file check."""
    role_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
    task_file = os.path.join(role_root, "tasks", "kube-install.yml")
    with open(task_file, encoding="utf-8") as fh:
        body = fh.read()
    gate_start = body.index("calico-node pod to be Ready before restarting coredns")
    gate_end = body.index("Restarts coredns after calico installation")
    assert gate_start < gate_end, "calico-node Ready gate must precede the coredns restart"
    block = body[gate_start:gate_end]
    for needle in (
        "kubernetes.core.k8s_info",
        "k8s-app=calico-node",
        "namespace: calico-system",
        "label_selectors:",
        "field_selectors:",
        "spec.nodeName={{ orchestration_host_hostname }}",
        "failed_when: false",
        "kube_calico_node_ready_retries",
        "kube_calico_node_ready_delay",
        "never became Ready",
        "containerStatuses",
        "query error:",
    ):
        assert needle in block, f"calico-node gate block must reference {needle!r}"
    assert block.count("spec.nodeName={{ orchestration_host_hostname }}") == 2, (
        "both polling phases must select the Kubernetes hostname, not the inventory alias")
    assert "spec.nodeName={{ inventory_hostname }}" not in block, (
        "the inventory alias can differ from the Kubernetes node name")
    # Regression pins (the #108 bug class): the pinned kubernetes.core module only
    # accepts the plural list params and namespace; the singular forms or
    # all_namespaces raise "Unsupported parameters" and failed_when:false hides it
    # behind an empty resources list.
    for banned in ("label_selector:", "field_selector:", "all_namespaces:"):
        assert banned not in block, (
            f"calico-node gate must use plural selector params; {banned!r} is "
            "unsupported by the pinned kubernetes.core and self-silences")
    # Regression pin: the tigera-operator puts calico-node in calico-system; a
    # namespace: kube-system scoped query silently matches zero pods and starves the gate.
    assert "namespace: kube-system" not in block, (
        "calico-node gate must not be namespace-scoped to kube-system "
        "(tigera-operator deploys calico-node in calico-system)")
    # Budget must live in defaults (scenario-tunable), not be hardcoded in the task.
    defaults_file = os.path.join(role_root, "defaults", "main.yml")
    with open(defaults_file, encoding="utf-8") as fh:
        defaults = fh.read()
    assert "kube_calico_node_ready_retries:" in defaults, "gate budget must live in defaults"
    assert "kube_calico_node_ready_delay:" in defaults, "gate delay must live in defaults"
