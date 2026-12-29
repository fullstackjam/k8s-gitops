"""Exercise the rebuild guards with local files and fake command handlers."""
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = (ROOT / "infrastructure/proxmox/rebuild/up.sh").read_text()
GUARD = SCRIPT[SCRIPT.index("while read -r vmid name order <&3; do"):
               SCRIPT.index("for tool in curl jq restic")]
BOOT = SCRIPT[SCRIPT.index('    if [ ! -f "$state/bootstrap-complete" ]; then'):
              SCRIPT.index("    poll 48 talos")]
MOCK = """
set -eu
state=$1
inventory=infrastructure/proxmox/pve/vm-autostart.tsv
die() { echo "$*" >&2; exit 1; }
mac() { echo "nic$1"; }
qm() {
    [ "$1" = config ] || exit 2
    cat "$state/etc/pve/qemu-server/$2.conf"
}
guest_ip() { echo fixture; }
talos() { echo "$*" >> "$state/calls"; }
"""


class TalosGuards(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = Path(tmp.name)

    def invoke(self, code):
        return subprocess.run(
            ["bash", "-c", MOCK + code.replace("/etc/pve/", "$state/etc/pve/"),
             "fixture", str(self.state)], cwd=ROOT, text=True, capture_output=True)

    def test_foreign_vm(self):
        vm = self.state / "etc/pve/qemu-server/100.conf"
        vm.parent.mkdir(parents=True)
        vm.write_text("name: talos-100\nnet0: virtio=nic0,bridge=vmbr0\n"
                      "net1: virtio=nic1,bridge=vmbr1\n"
                      "virtio0: local-zfs:disk,serial=LABDATA100\n")
        self.assertIn("no matching Talos", self.invoke(GUARD).stderr)
        (self.state / "config").mkdir()
        (self.state / "config/secrets.yaml").write_text("fixture")
        (self.state / "100.owned").touch()
        rejected = self.invoke(GUARD)
        self.assertNotEqual(rejected.returncode, 0)
        self.assertIn("outside this rebuild", rejected.stderr)
        vm.write_text(vm.read_text() + "tags: cloudlab-talos\n")
        self.assertEqual(self.invoke(GUARD).returncode, 0)

    def test_bootstrap_once(self):
        for _ in range(2):
            self.assertEqual(self.invoke(BOOT).returncode, 0)
        self.assertEqual((self.state / "calls").read_text(), "fixture bootstrap\n")

    def test_interrupted_bootstrap(self):
        (self.state / "bootstrap-started").touch()
        rejected = self.invoke(BOOT)
        self.assertNotEqual(rejected.returncode, 0)
        self.assertIn("outcome unknown", rejected.stderr)
        self.assertFalse((self.state / "calls").exists())

    def test_storage_and_network_before_bootstrap(self):
        checks = SCRIPT[SCRIPT.index("volume_ready() {"):SCRIPT.index('if [ "$stage" != recover ]')]
        fixture = """
talos() {
    case "$3" in
        volumestatus) echo '{"spec":{"phase":"ready","filesystem":"xfs"}}' ;;
        mounts) echo '{"spec":{"target":"/var/mnt/longhorn","filesystemType":"xfs"}}' ;;
        addresses) echo '{"spec":{"address":"172.29.233.11/24"}} {"spec":{"address":"192.168.2.100/24"}}' ;;
        nodeip) echo '{"spec":{"addresses":["172.29.233.11"]}}' ;;
        timestatus) echo '{"spec":{"synced":true}}' ;;
        *) return 1 ;;
    esac
}
volume_ready 172.29.233.11
network_ready 172.29.233.11 100
clock_ready 172.29.233.11
"""
        result = self.invoke(checks + fixture)
        self.assertEqual(result.returncode, 0, result.stderr)
        for old, bad in (("ready", "failed"), ("/var/mnt/longhorn", "/wrong"),
                         ("192.168.2.100", "192.168.2.105"), ("true", "false")):
            with self.subTest(old=old):
                self.assertNotEqual(self.invoke(checks + fixture.replace(old, bad, 1)).returncode, 0)

    def test_data_disk_bus_and_identity(self):
        self.assertIn('--virtio0 "local-zfs:200,serial=LABDATA$vmid"', SCRIPT)
        self.assertIn('config.virtio0', (ROOT / "infrastructure/ansible/verify.yml").read_text())
        self.assertIn('virtio-blk-pci,drive=vol,serial=LABDATA$vm', (ROOT / "tests/boot-talos.sh").read_text())
