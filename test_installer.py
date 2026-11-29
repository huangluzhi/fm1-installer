from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from unittest.mock import Mock, patch

from device import Device, Flasher, NEW, OLD, compatible
from sources import BY_KEY, ENTRIES, Release, Sources, hash_bytes


def fake_package(product):
    data = bytearray(1200)
    for index, character in enumerate(product.ljust(20, "\0")):
        data[index * 48 + 47] = (ord(character) + index + 1) % 256 if character != "\0" else 125
    return bytes(data)


class SourceTests(TestCase):
    def test_catalog_omits_groove_os(self):
        self.assertEqual(len(ENTRIES), 29)
        self.assertEqual(len(BY_KEY), len(ENTRIES))
        self.assertNotIn("groove", BY_KEY)

    def test_hash_and_model_match_required(self):
        wrong = fake_package("SMK-37_016")
        regular = fake_package("FM-1_900")
        with TemporaryDirectory() as temp:
            manager = Sources(Path(temp))
            url = "https://example.invalid/FM-1.fwsc"
            release = Release("sloop", "2.8.5", url, url, sha=hash_bytes(regular), product="FM-1_900")
            with patch("sources.get", return_value=wrong):
                with self.assertRaisesRegex(ValueError, "SHA-256"):
                    manager.obtain(release)
                with self.assertRaisesRegex(ValueError, "设备标识"):
                    manager.obtain(replace(release, sha=hash_bytes(wrong)))
            with patch("sources.get", return_value=regular):
                self.assertEqual(manager.obtain(release).read_bytes(), regular)

    def test_cached_release_is_marked_stale_on_network_failure(self):
        release = Release("sloop", "2.8.5", "https://example.invalid/", checked=1234)
        with TemporaryDirectory() as temp:
            manager = Sources(Path(temp))
            with patch.object(manager, "hub", return_value={}), patch.object(manager, "check", side_effect=OSError("offline")):
                found = manager.refresh({"sloop": release}, Mock(), only="sloop")["sloop"]
        self.assertEqual((found.version, found.checked, found.error), ("2.8.5", 1234, "offline"))

    def test_compatibility_only_from_same_release_hash(self):
        release = Release("sloop", "2.8.5", "https://example.invalid/", sha="a" * 64)
        row = {"version": "2.8.5", "chip": "new", "sha256": "b" * 64}
        self.assertEqual(Sources.with_hub(release, row).chip, "")
        self.assertTrue(compatible(Sources.with_hub(release, {**row, "sha256": "a" * 64}), NEW))


class InstallTests(TestCase):
    def fake_flasher(self, root):
        flasher = Flasher(Path("M-Flasher.exe"), root, Mock())
        flasher.read_device = Mock(return_value=Device("device-path", "M-VAVE FM-1", OLD, "FM-1 016 (stock)", "A"))
        flasher.restart = Mock()
        flasher.backup = Mock(return_value=root / "backups" / "a.bin")
        flasher.write_firmware = Mock(side_effect=lambda dev, *_args, expected_stock=None:
                                     replace(dev, firmware=f"FM-1 {expected_stock:03} (stock)") if expected_stock else dev)
        return flasher

    def test_flash_requires_successful_backup(self):
        with TemporaryDirectory() as temp:
            flasher = self.fake_flasher(Path(temp))
            flasher.backup.side_effect = ValueError("backup failed")
            with self.assertRaisesRegex(ValueError, "backup failed"):
                flasher.install(Release("sloop", "2.8.5", "https://example.invalid/"), Mock())
            flasher.write_firmware.assert_not_called()

    def test_new_chip_refuses_old_only_or_unverified_package(self):
        with TemporaryDirectory() as temp:
            flasher = self.fake_flasher(Path(temp))
            flasher.read_device.return_value = replace(flasher.read_device.return_value, flash=NEW)
            for chip in ("old", ""):
                with self.assertRaisesRegex(ValueError, "兼容"):
                    flasher.install(Release("orbit", "1.0.1B", "https://example.invalid/", chip=chip), Mock())
            flasher.write_firmware.assert_not_called()

    def test_viscera_writes_v15_then_target_after_reidentifying_device(self):
        with TemporaryDirectory() as temp, patch("device.time.sleep"):
            flasher = self.fake_flasher(Path(temp))
            initial = flasher.read_device.return_value
            flasher.read_device.side_effect = [initial, replace(initial, firmware="FM-1 015 (stock)")]
            sources = Mock()
            sources.obtain.side_effect = ["viscera.fwsc", "v15.fwsc"]
            flasher.install(Release("viscera", "2.9.2", "https://example.invalid/"), sources)
            self.assertEqual([call.args[1] for call in flasher.write_firmware.call_args_list], ["v15.fwsc", "viscera.fwsc"])
            self.assertEqual(flasher.restart.call_count, 2)
            flasher.backup.assert_called_once_with(initial)


if __name__ == "__main__":
    main()
