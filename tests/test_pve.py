"""Exercise the PVE installer policy with local, disposable source files."""
from configparser import ConfigParser
from pathlib import Path
import tempfile
import unittest

import yaml

from infrastructure.ansible.files.pve_sources import MIRROR, PVE_FILE, plan

ROOT = Path(__file__).resolve().parents[1]
ANSIBLE = ROOT / "infrastructure/ansible"
DEBIAN = """Types: deb
URIs: http://deb.debian.org/debian/
Suites: trixie trixie-updates
Components: main contrib non-free-firmware
Signed-By: /usr/share/keyrings/debian-archive-keyring.gpg

Types: deb
URIs: http://security.debian.org/debian-security/
Suites: trixie-security
Components: main contrib non-free-firmware
Signed-By: /usr/share/keyrings/debian-archive-keyring.gpg
"""


class PveInstaller(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.apt = Path(tmp.name)
        self.parts = self.apt / "sources.list.d"
        self.parts.mkdir()
        self.debian = self.parts / "debian.sources"
        self.debian.write_text(DEBIAN)
        for name, repo, component in [
            ("ceph", "ceph-tentacle", "enterprise"),
            ("pve-enterprise", "pve", "pve-enterprise"),
        ]:
            (self.parts / (name + ".sources")).write_text(
                f"Types: deb\nURIs: https://enterprise.proxmox.com/debian/{repo}\n"
                f"Suites: trixie\nComponents: {component}\n"
                "Signed-By: /usr/share/keyrings/proxmox-archive-keyring.gpg\n"
            )

    def test_fresh_retry_and_convergence(self):
        first = plan(self.apt)
        self.assertTrue(first["pending"])
        self.assertEqual(self.debian.read_text(), DEBIAN)
        self.assertFalse((self.parts / PVE_FILE).exists())
        files = first["sources"]
        self.assertIn(f"{MIRROR}/proxmox/debian/pve", files[PVE_FILE])
        self.assertIn("Components: pve-no-subscription", files[PVE_FILE])
        self.assertIn("Signed-By: /usr/share/keyrings/proxmox-archive-keyring.gpg", files[PVE_FILE])
        for name in ("ceph.sources", "pve-enterprise.sources"):
            self.assertTrue(files[name].endswith("Enabled: no\n"))
        self.assertEqual(files["debian.sources"].count(MIRROR), 2)
        self.assertIn("Suites: trixie-security", files["debian.sources"])
        for name, text in files.items():
            (self.parts / name).write_text(text)
            self.assertEqual(plan(self.apt)["sources"], files)
        self.assertFalse(plan(self.apt)["pending"])

    def test_reject_overrides_and_wrong_release(self):
        for name, text in [
            ("sources.list", "deb https://example.org/ trixie main"),
            ("sources.list.d/custom.list", "deb https://example.org/ trixie main"),
            ("sources.list.d/" + PVE_FILE, "custom"),
            ("sources.list.d/debian.sources", DEBIAN.replace("trixie", "bookworm")),
            ("sources.list.d/debian.sources", DEBIAN + "Trusted: yes\n"),
            ("sources.list.d/debian.sources", DEBIAN.split("\n\n")[0]),
            ("sources.list.d/ceph.sources", "custom"),
        ]:
            with self.subTest(name=name):
                path = self.apt / name
                original = path.read_text() if path.exists() else None
                path.write_text(text)
                with self.assertRaises(ValueError):
                    plan(self.apt)
                self.assertEqual(path.read_text(), text)
                if original is None:
                    path.unlink()
                else:
                    path.write_text(original)

    def test_guard_order_and_no_activation_writes(self):
        tasks = yaml.safe_load((ANSIBLE / "site.yml").read_text())[0]["tasks"]
        index = next(i for i, t in enumerate(tasks) if t.get("ansible.builtin.import_tasks") == "initialize.yml")
        self.assertEqual(tasks[index]["when"], "activate == '0'")
        self.assertNotIn("guard", tasks[index].get("tags", []))
        self.assertIn("guard", tasks[index - 1]["tags"])
        self.assertLess(index, next(i for i, t in enumerate(tasks) if "ansible.builtin.git" in t))
        init = yaml.safe_load((ANSIBLE / "initialize.yml").read_text())
        block = init[0]["block"]
        self.assertIn("--error-on=any", block[-2]["ansible.builtin.command"]["argv"])
        self.assertTrue(block[-1]["ansible.builtin.copy"]["backup"])
        packages = next(t["ansible.builtin.apt"] for t in init if "ansible.builtin.apt" in t)
        self.assertTrue(packages["fail_on_autoremove"])
        self.assertEqual(packages["state"], "present")
        self.assertNotIn("qemu-guest-agent", packages["name"])

    def test_diagnostics_and_ssh_jail(self):
        tasks = yaml.safe_load((ANSIBLE / "initialize.yml").read_text())
        packages = [t["ansible.builtin.apt"] for t in tasks if "ansible.builtin.apt" in t]
        self.assertTrue({"linux-cpupower", "lm-sensors", "smartmontools", "nftables"}
                        <= set(packages[0]["name"]))
        fail2ban = next(pkg for pkg in packages if pkg["name"] == "fail2ban")
        self.assertEqual(fail2ban["policy_rc_d"], 101)
        self.assertTrue(fail2ban["fail_on_autoremove"])
        copies = [t["ansible.builtin.copy"] for t in tasks if "ansible.builtin.copy" in t]
        boot = next(c for c in copies if c["dest"].startswith("/etc/modules-load.d/"))
        self.assertEqual(boot["content"], "msr\n")
        load = next(t for t in tasks if t.get("ansible.builtin.command") == "modprobe msr")
        self.assertEqual(load["args"]["creates"], "/sys/module/msr")
        jail = next(c for c in copies if c["dest"].startswith("/etc/fail2ban/jail.d/"))
        config = ConfigParser()
        config.read(ANSIBLE / "files" / jail["src"])
        self.assertEqual(config.sections(), ["sshd"])
        policy = config["sshd"]
        self.assertTrue(policy.getboolean("enabled"))
        self.assertEqual((policy["port"], policy["backend"]), ("22", "systemd"))
        self.assertIn("_COMM=sshd-session", policy["journalmatch"])
        self.assertEqual(policy["banaction"], "nftables[type=multiport]")
        self.assertEqual((policy["maxretry"], policy["findtime"], policy["bantime"]),
                         ("5", "10m", "10m"))
        validation = next(i for i, t in enumerate(tasks)
                          if t.get("ansible.builtin.command") == "fail2ban-client -t")
        services = [i for i, t in enumerate(tasks) if "ansible.builtin.systemd_service" in t]
        self.assertLess(validation, min(services))
        self.assertTrue(tasks[services[0]]["ansible.builtin.systemd_service"]["enabled"])
        self.assertIn("ssh_jail.changed", tasks[services[1]]["when"])
        self.assertEqual(tasks[-1]["ansible.builtin.command"], "fail2ban-client status sshd")
