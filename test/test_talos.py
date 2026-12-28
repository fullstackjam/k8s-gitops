"""Exercise the rebuild guards with local files and fake command handlers."""
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = (ROOT / "proxmox/rebuild/up.sh").read_text()
GUARD = SCRIPT[SCRIPT.index("while read -r vmid name order <&3; do"):
               SCRIPT.index("for tool in curl jq restic")]
BOOT = SCRIPT[SCRIPT.index('    if [ ! -f "$state/bootstrap-complete" ]; then'):
              SCRIPT.index("    poll 48 talos")]
MOCK = """
set -eu
state=$1
inventory=proxmox/pve/vm-autostart.tsv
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
                      "scsi1: local-zfs:disk,serial=LABDATA100\n")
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
