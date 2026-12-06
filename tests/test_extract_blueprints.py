import hashlib
import io
import json
import struct
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from Tools.BlueprintExtractor.extract_blueprints import (
    download_unp4k,
    ensure_current_unp4k_manifest,
    extract_blueprints,
    find_extracted_file,
    find_unp4k,
    run_command,
    update_unp4k_manifest,
)
from Tools.BlueprintExtractor.blueprint_parser import (
    BlueprintParser,
    round_six,
    seconds,
)
from Tools.BlueprintExtractor.datacore import DataCoreFile, format_guid


class ExtractBlueprintsTests(unittest.TestCase):
    def test_find_unp4k_uses_windows_command_first_on_windows(self):
        with (
            patch(
                "Tools.BlueprintExtractor.extract_blueprints.platform.system",
                return_value="Windows",
            ),
            patch(
                "Tools.BlueprintExtractor.extract_blueprints.shutil.which",
                side_effect=lambda name: "/tools/unp4k.exe" if name == "unp4k.exe" else None,
            ) as which,
        ):
            self.assertEqual(find_unp4k(None), "/tools/unp4k.exe")

        self.assertEqual(which.call_args_list[0].args, ("unp4k.exe",))

    def test_find_extracted_file_selects_english_file(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            other = root / "french" / "global.ini"
            english = root / "Data" / "Localization" / "English" / "global.ini"
            other.parent.mkdir(parents=True)
            english.parent.mkdir(parents=True)
            other.touch()
            english.touch()

            self.assertEqual(
                find_extracted_file(root, "global.ini", english=True), english
            )

    def test_datacore_helpers_format_values(self):
        self.assertEqual(
            format_guid(bytes(range(16))), "07060504-0302-0100-0f0e-0d0c0b0a0908"
        )
        self.assertEqual(seconds({"days": 1, "hours": 2, "minutes": 3, "seconds": 4}), 93784)
        self.assertEqual(round_six(2.0), 2)
        self.assertEqual(round_six(0.12345678), 0.123457)

    def test_datacore_reader_reads_a_struct_instance(self):
        header = [0] * 30
        header[1] = 8
        header[4:30] = [
            1,  # structs
            1,  # properties
            0,  # enums
            1,  # maps
            0,  # records
            0,  # bools
            0,  # int8
            0,  # int16
            0,  # int32
            0,  # int64
            0,  # uint8
            0,  # uint16
            0,  # uint32
            0,  # uint64
            0,  # float
            0,  # double
            0,  # guids
            0,  # strings
            0,  # localized strings
            0,  # enum values
            0,  # smart pointers
            0,  # weak pointers
            0,  # references
            0,  # enum offsets
            0,  # text size
            4,  # blob size
        ]
        contents = b"".join(
            (
                struct.pack("<30I", *header),
                struct.pack("<IIHHI", 0, 0xFFFFFFFF, 1, 0, 0),
                struct.pack("<IHHHH", 2, 0, 8, 0, 0),
                struct.pack("<II", 1, 0),
                b"T\0x\0",
                struct.pack("<I", 42),
            )
        )

        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "tiny.dcb"
            path.write_bytes(contents)

            data = DataCoreFile(path)

            self.assertEqual(data.instance(0, 0), {"_t": "T", "x": 42})

    def test_blueprint_parser_builds_recipe_json(self):
        blueprint_guid = "blueprint-guid"
        item_guid = "item-guid"
        resource_guid = "resource-guid"
        records = [
            {"guid": "global-guid", "si": 0, "ii": 0, "name": "global.params"},
            {"guid": blueprint_guid, "si": 1, "ii": 0, "name": "blueprint.test"},
            {"guid": item_guid, "si": 2, "ii": 0, "name": "entity.test"},
            {"guid": resource_guid, "si": 3, "ii": 0, "name": "resource.test"},
            {"guid": "dismantle-guid", "si": 4, "ii": 0, "name": "dismantle.generic"},
        ]
        record_data = {
            (0, 0): {
                "defaultBlueprintSelection": {"blueprintRecords": []},
                "dismantleBlacklistResources": [],
                "dismantleBlacklistEntityClasses": [],
            },
            (1, 0): {
                "blueprint": {
                    "_t": "CraftingBlueprint",
                    "processSpecificData": {
                        "_t": "CraftingProcess_Craft",
                        "entityClass": ("ref", item_guid),
                    },
                    "category": None,
                    "tiers": [
                        {
                            "recipe": {
                                "costs": {
                                    "craftTime": {"minutes": 2},
                                    "mandatoryCost": {
                                        "_t": "CraftingCost_Resource",
                                        "resource": ("ref", resource_guid),
                                        "quantity": {"standardCargoUnits": 0.5},
                                        "minQuality": 10,
                                    },
                                }
                            }
                        }
                    ],
                }
            },
            (2, 0): {"Components": []},
            (3, 0): {"displayName": "@mat.iron"},
            (4, 0): {
                "blueprint": {
                    "_t": "GenericCraftingBlueprint",
                    "processSpecificData": {
                        "_t": "GenericCraftingProcess_Dismantle",
                        "efficiency": 0.5,
                        "dismantleTime": {"seconds": 15},
                    },
                }
            },
        }

        class FakeDataCore:
            def __init__(self, _path):
                pass

            def records(self):
                return records

            def struct_name(self, index):
                return {
                    0: "CraftingGlobalParams",
                    1: "CraftingBlueprintRecord",
                    2: "EntityRecord",
                    3: "ResourceRecord",
                    4: "CraftingBlueprintRecord",
                }[index]

            def instance(self, struct_index, instance_index, follow=True):
                return record_data[(struct_index, instance_index)]

        with patch(
            "Tools.BlueprintExtractor.blueprint_parser.DataCoreFile", FakeDataCore
        ):
            with tempfile.TemporaryDirectory() as temp_dir:
                localization = Path(temp_dir) / "global.ini"
                localization.write_text("mat.iron=Iron\n", encoding="utf-8")
                parsed = BlueprintParser(Path("unused.dcb"), localization).parse()

        self.assertEqual(len(parsed), 1)
        blueprint = parsed[0]
        self.assertEqual(blueprint["UUID"], blueprint_guid)
        self.assertEqual(blueprint["Output"]["Name"], "test")
        self.assertEqual(blueprint["Tiers"][0]["CraftTimeSeconds"], 120)
        self.assertEqual(
            blueprint["Tiers"][0]["Requirements"]["Children"][0],
            {
                "Kind": "resource",
                "UUID": resource_guid,
                "Name": "Iron",
                "QuantityScu": 0.5,
                "MinQuality": 10,
            },
        )

    def test_dismantle_returns_skip_unselected_choice_options(self):
        parser = BlueprintParser.__new__(BlueprintParser)
        requirements = {
            "Kind": "root",
            "Children": [
                {
                    "Kind": "resource",
                    "UUID": "fixed-resource",
                    "Name": "Fixed",
                    "QuantityScu": 1,
                },
                {
                    "Kind": "group",
                    "Key": "choice",
                    "RequiredCount": 2,
                    "Children": [
                        {
                            "Kind": "resource",
                            "UUID": f"choice-{index}",
                            "Name": "Choice",
                            "QuantityScu": 1,
                        }
                        for index in range(3)
                    ],
                },
            ],
        }

        with self.assertLogs(
            "Tools.BlueprintExtractor.blueprint_parser", level="WARNING"
        ) as captured_logs:
            returns = parser._dismantle_returns(requirements, 0.5, set())

        self.assertEqual([item["UUID"] for item in returns], ["fixed-resource"])
        self.assertIn("requires 2 of 3 options", captured_logs.output[0])

    def test_missing_dismantle_settings_raise_an_error(self):
        class NoDismantleData:
            records = []

            @staticmethod
            def struct_name(_struct_index):
                return "OtherRecord"

        parser = BlueprintParser.__new__(BlueprintParser)
        parser.data = NoDismantleData()
        parser.records = []

        with self.assertRaisesRegex(
            ValueError, "no generic dismantle blueprint settings"
        ):
            parser._dismantle_settings()

    def test_run_command_logs_output_while_tool_runs(self):
        with self.assertLogs(
            "Tools.BlueprintExtractor.extract_blueprints", level="INFO"
        ) as captured_logs:
            run_command(
                [
                    sys.executable,
                    "-c",
                    "print('extracting file'); print('tool warning', file=__import__('sys').stderr)",
                ],
                Path.cwd(),
                timeout=10,
                description="Test extraction",
            )

        self.assertTrue(any("extracting file" in line for line in captured_logs.output))
        self.assertTrue(any("tool warning" in line for line in captured_logs.output))
        self.assertTrue(any("complete" in line for line in captured_logs.output))

    def test_downloads_and_checks_pinned_unp4k_archive(self):
        executable_data = b"test executable"
        archive_buffer = io.BytesIO()
        with zipfile.ZipFile(archive_buffer, "w") as archive:
            archive.writestr("unp4k", executable_data)
        archive_data = archive_buffer.getvalue()
        archive_hash = hashlib.sha256(archive_data).hexdigest()

        with tempfile.TemporaryDirectory() as temp_dir:
            manifest_path = Path(temp_dir) / "unp4k.json"
            manifest_path.write_text(
                json.dumps(
                    {
                        "version": "v5.0.5",
                        "assets": {
                            "Linux-x64": {
                                "url": "https://github.com/dolkensp/unp4k/releases/download/v5.0.5/test.zip",
                                "sha256": archive_hash,
                            }
                        },
                    }
                ),
                encoding="utf-8",
            )
            expected_path = (
                Path(temp_dir)
                / ".tools"
                / "unp4k-v5.0.5"
                / "unp4k"
            )
            with (
                patch(
                    "Tools.BlueprintExtractor.extract_blueprints.__file__",
                    str(Path(temp_dir) / "extract_blueprints.py"),
                ),
                patch(
                    "Tools.BlueprintExtractor.extract_blueprints.UNP4K_MANIFEST_PATH",
                    manifest_path,
                ),
                patch(
                    "Tools.BlueprintExtractor.extract_blueprints.platform.system",
                    return_value="Linux",
                ),
                patch(
                    "Tools.BlueprintExtractor.extract_blueprints.platform.machine",
                    return_value="x86_64",
                ),
                patch(
                    "Tools.BlueprintExtractor.extract_blueprints.fetch_unp4k_manifest",
                    return_value={
                        "version": "v5.0.5",
                        "release_url": "https://github.com/dolkensp/unp4k/releases/tag/v5.0.5",
                        "assets": {
                            "Linux-x64": {
                                "name": "unp4k-linux-x64-v5.0.5.zip",
                                "url": "https://github.com/dolkensp/unp4k/releases/download/v5.0.5/test.zip",
                                "sha256": archive_hash,
                            }
                        },
                    },
                ),
                patch(
                    "Tools.BlueprintExtractor.extract_blueprints.urllib.request.urlopen",
                    return_value=io.BytesIO(archive_data),
                ),
            ):
                self.assertEqual(download_unp4k(), str(expected_path))

            self.assertEqual(expected_path.read_bytes(), executable_data)
            self.assertTrue(expected_path.stat().st_mode & 0o111)

    def test_auto_generates_missing_unp4k_manifest(self):
        manifest = {
            "version": "v6.2.1",
            "release_url": "https://github.com/dolkensp/unp4k/releases/tag/v6.2.1",
            "assets": {
                "Linux-x64": {
                    "name": "unp4k-linux-x64-v6.2.1.zip",
                    "url": "https://github.com/dolkensp/unp4k/releases/download/v6.2.1/test.zip",
                    "sha256": "a" * 64,
                }
            },
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "missing" / "unp4k.json"
            with patch(
                "Tools.BlueprintExtractor.extract_blueprints.fetch_unp4k_manifest",
                return_value=manifest,
            ):
                self.assertEqual(ensure_current_unp4k_manifest(path), manifest)

            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), manifest)

    def test_auto_refreshes_outdated_unp4k_manifest(self):
        latest_manifest = {
            "version": "v6.2.1",
            "release_url": "https://github.com/dolkensp/unp4k/releases/tag/v6.2.1",
            "assets": {},
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "unp4k.json"
            path.write_text(
                json.dumps({"version": "v5.0.5", "assets": {}}),
                encoding="utf-8",
            )
            with patch(
                "Tools.BlueprintExtractor.extract_blueprints.fetch_unp4k_manifest",
                return_value=latest_manifest,
            ):
                self.assertEqual(
                    ensure_current_unp4k_manifest(path), latest_manifest
                )

            self.assertEqual(
                json.loads(path.read_text(encoding="utf-8")), latest_manifest
            )

    def test_update_flag_data_writes_supported_release_details(self):
        release = {
            "tag_name": "v6.2.1",
            "assets": [
                {
                    "name": "unp4k-linux-x64-v6.2.1.zip",
                    "browser_download_url": "https://github.com/dolkensp/unp4k/releases/download/v6.2.1/unp4k-linux-x64-v6.2.1.zip",
                    "digest": "sha256:" + ("a" * 64),
                },
                {
                    "name": "unforge-linux-x64-v6.2.1.zip",
                    "browser_download_url": "https://github.com/dolkensp/unp4k/releases/download/v6.2.1/unforge-linux-x64-v6.2.1.zip",
                    "digest": "sha256:" + ("b" * 64),
                },
            ],
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            manifest_path = Path(temp_dir) / "unp4k.json"
            with (
                patch(
                    "Tools.BlueprintExtractor.extract_blueprints.UNP4K_MANIFEST_PATH",
                    manifest_path,
                ),
                patch(
                    "Tools.BlueprintExtractor.extract_blueprints.urllib.request.urlopen",
                    return_value=io.BytesIO(json.dumps(release).encode()),
                ),
            ):
                version = update_unp4k_manifest()

            self.assertEqual(version, "v6.2.1")
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(manifest["version"], "v6.2.1")
            self.assertEqual(
                manifest["assets"]["Linux-x64"]["sha256"], "a" * 64
            )
            self.assertEqual(len(manifest["assets"]), 1)

    def test_extracts_and_parses_files_without_a_shell(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            p4k = root / "Data.p4k"
            p4k.touch()
            unp4k = root / "unp4k"
            unp4k.write_text(
                "#!/usr/bin/env python3\n"
                "import pathlib, sys\n"
                "if sys.argv[2] == 'Game2.dcb':\n"
                "    path = pathlib.Path('Data/Game2.dcb')\n"
                "else:\n"
                "    path = pathlib.Path('Data/Localization/English/global.ini')\n"
                "path.parent.mkdir(parents=True, exist_ok=True)\n"
                "path.write_text('test')\n",
                encoding="utf-8",
            )
            unp4k.chmod(0o755)
            output = root / "out" / "blueprints.json"

            with patch(
                "Tools.BlueprintExtractor.extract_blueprints.parse_blueprints",
                side_effect=lambda dcb, ini: [
                    {"dcb": dcb.name, "ini": ini.name}
                ],
            ) as parser:
                has_english_names = extract_blueprints(
                    p4k, str(unp4k), output, timeout=30
                )

            self.assertTrue(has_english_names)
            self.assertEqual(parser.call_count, 1)
            self.assertEqual(parser.call_args.args[0].name, "Game2.dcb")
            self.assertEqual(parser.call_args.args[1].name, "global.ini")
            self.assertEqual(
                json.loads(output.read_text(encoding="utf-8")),
                [{"dcb": "Game2.dcb", "ini": "global.ini"}],
            )


if __name__ == "__main__":
    unittest.main()
