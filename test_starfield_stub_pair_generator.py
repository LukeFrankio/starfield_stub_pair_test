from __future__ import annotations

import struct
import tempfile
import unittest
from pathlib import Path

import starfield_stub_pair_generator as generator


class StarfieldStubPairGeneratorTests(unittest.TestCase):
    def test_build_empty_starfield_small_master_sets_expected_header_flags(self) -> None:
        plugin_bytes = generator.build_empty_starfield_small_master(
            author="Test",
            description="Example",
        )

        self.assertGreaterEqual(len(plugin_bytes), 24)
        self.assertEqual(plugin_bytes[:4], b"TES4")

        signature, data_size, flags, form_id, revision, version, unknown = struct.unpack(
            "<4sIIIIHH",
            plugin_bytes[:24],
        )

        self.assertEqual(signature, b"TES4")
        self.assertEqual(data_size, len(plugin_bytes) - 24)
        self.assertEqual(flags, generator.TES4_FLAG_MASTER | generator.TES4_FLAG_SMALL_MASTER)
        self.assertEqual(form_id, 0)
        self.assertEqual(revision, 0)
        self.assertEqual(version, generator.STARFIELD_RECORD_VERSION)
        self.assertEqual(unknown, 0)
        self.assertIn(b"HEDR", plugin_bytes)
        self.assertIn(b"CNAM", plugin_bytes)
        self.assertIn(b"SNAM", plugin_bytes)
        self.assertIn(b"BNAM", plugin_bytes)
        self.assertNotIn(b"GRUP", plugin_bytes)

    def test_build_empty_starfield_general_ba2_uses_version_2_header(self) -> None:
        archive_bytes = generator.build_empty_starfield_general_ba2()

        self.assertEqual(len(archive_bytes), 32)
        self.assertEqual(archive_bytes[:4], b"BTDX")

        magic, version, archive_type, file_count, names_offset, unknown_0, unknown_1 = struct.unpack(
            "<4sI4sIQII",
            archive_bytes,
        )

        self.assertEqual(magic, b"BTDX")
        self.assertEqual(version, generator.STARFIELD_BA2_GENERAL_VERSION)
        self.assertEqual(archive_type, b"GNRL")
        self.assertEqual(file_count, 0)
        self.assertEqual(names_offset, len(archive_bytes))
        self.assertEqual(unknown_0, 0)
        self.assertEqual(unknown_1, 0)

    def test_generate_pairs_creates_plugin_and_main_ba2_files(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            output_directory = Path(temporary_directory)
            config = generator.GenerationConfig(
                output_directory=output_directory,
                prefix="Pair",
                count=2,
                start_index=0,
                digits=3,
                create_packages=False,
                keep_loose_files=True,
                write_plugins_txt_snippet=False,
                seven_zip_executable=None,
            )

            report = generator.generate_pairs(config)

            self.assertEqual(report.generated_pairs, 2)
            self.assertEqual(report.created_packages, 0)
            self.assertTrue((output_directory / "Pair000.esm").is_file())
            self.assertTrue((output_directory / "Pair000 - Main.ba2").is_file())
            self.assertTrue((output_directory / "Pair001.esm").is_file())
            self.assertTrue((output_directory / "Pair001 - Main.ba2").is_file())


if __name__ == "__main__":
    unittest.main()
