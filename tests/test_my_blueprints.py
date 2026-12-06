import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from Tools.MyBlueprints.my_blueprints import (
    extract_possible_rewards,
    load_catalog,
    load_starstrings,
    main,
    match_contract_events,
    match_events,
    normalize_name,
    parse_received_blueprint,
    parse_starstrings_contract,
    render_markdown,
    scan_log_data,
    scan_logs,
    write_report,
)


class MyBlueprintsTests(unittest.TestCase):
    def test_parse_notification_with_markup_and_blueprint_tag(self):
        line = (
            '<2025-01-02T03:04:05.000Z> [Notice] Added notification '
            '"<EM4>Received Blueprint: Aurora MR: " [87] [BP]</EM4>"'
        )

        self.assertEqual(parse_received_blueprint(line), "Aurora MR")

    def test_parse_skips_notification_updates(self):
        line = (
            'UpdateNotificationItem: "<EM4>Received Blueprint: Aurora MR: '
            '" [87]</EM4>"'
        )

        self.assertIsNone(parse_received_blueprint(line))

    def test_parse_starstrings_contract_marker_without_confirming_ownership(self):
        line = (
            '<2025-01-02T03:04:05.000Z> [Notice] Added notification '
            '"Contract Accepted: VIP Client Needs Protection [200 Rep] '
            '[BP]*: " [159] to queue.'
        )

        self.assertEqual(
            parse_starstrings_contract(line),
            {
                "title": "VIP Client Needs Protection [200 Rep]",
                "shared_title": True,
            },
        )
        self.assertIsNone(
            parse_starstrings_contract(
                'UpdateNotificationItem: "Contract Accepted: '
                'VIP Client Needs Protection [BP]: " [159]'
            )
        )

    def test_normalize_name_ignores_markup_case_and_punctuation(self):
        self.assertEqual(
            normalize_name('<EM4> MIL-3B "Balandin" [BP]</EM4>'),
            "mil 3b balandin",
        )

    def test_scan_logs_deduplicates_names_per_file_and_tracks_evidence(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            game_dir = Path(temp_dir)
            backup_dir = game_dir / "logbackups"
            backup_dir.mkdir()
            (game_dir / "Game.log").write_text(
                'Received Blueprint: Aurora MR: " [87]\n'
                'UpdateNotificationItem: "Received Blueprint: Aurora MR: " [87]\n',
                encoding="utf-8",
            )
            (backup_dir / "old.log").write_text(
                'Received Blueprint: Aurora MR: " [87]\n'
                'Received Blueprint: New Name: " [88]\n',
                encoding="utf-8",
            )

            events = scan_logs(game_dir)

        self.assertEqual(set(events), {"aurora mr", "new name"})
        self.assertEqual(len(events["aurora mr"]), 2)
        self.assertEqual(events["aurora mr"][0]["file"], "Game.log")
        self.assertEqual(events["aurora mr"][0]["line"], 1)

    def test_scan_log_data_finds_contract_markers_separately(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            game_dir = Path(temp_dir)
            log_path = game_dir / "Game.log"
            log_path.write_text(
                'Contract Accepted: Cargo Hauling Opportunity [BP]: " [85]\n'
                'Contract Accepted: Cargo Hauling Opportunity [BP]: " [85]\n'
                'Received Blueprint: Aurora MR: " [87]\n',
                encoding="utf-8",
            )

            received, contracts = scan_log_data(game_dir)

        self.assertEqual(set(received), {"aurora mr"})
        self.assertEqual(set(contracts), {"cargo hauling opportunity"})
        self.assertEqual(len(contracts["cargo hauling opportunity"]), 1)

    def test_match_events_only_confirms_unique_exact_catalog_matches(self):
        catalog = [
            {"UUID": "known-id", "Key": "known-key", "Output": {"Name": "Aurora MR"}},
            {"UUID": "close-id", "Key": "close-key", "Output": {"Name": "Aurora ES"}},
        ]
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "catalog.json"
            path.write_text(json.dumps(catalog), encoding="utf-8")
            catalog_index = load_catalog(path)

        evidence = [{"file": "Game.log", "line": 10, "timestamp": None}]
        confirmed, review = match_events(
            {
                "aurora mr": [{"logged_name": "Aurora MR", **evidence[0]}],
                "aurora es": [{"logged_name": "Aurora ES", **evidence[0]}],
                "unknown": [{"logged_name": "Unknown", **evidence[0]}],
            },
            catalog_index,
        )

        self.assertEqual({row["uuid"] for row in confirmed}, {"known-id", "close-id"})
        self.assertEqual(len(review), 1)
        self.assertEqual(review[0]["reason"], "no_exact_catalog_match")
        self.assertEqual(review[0]["logged_name"], "Unknown")

    def test_write_report_creates_parent_directory(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "nested" / "report.json"
            write_report(path, {"confirmed_blueprints": []})

            self.assertEqual(
                json.loads(path.read_text(encoding="utf-8")),
                {"confirmed_blueprints": []},
            )

    def test_write_report_can_save_markdown(self):
        report = {
            "generated_at": "2026-12-06T16:00:00+00:00",
            "log_files_scanned": 1,
            "unique_notifications": 1,
            "confirmed_blueprints": [
                {
                    "name": "Aurora | MR",
                    "uuid": "known-id",
                    "logged_name": "Aurora MR",
                    "evidence": [{"file": "Game.log", "line": 10}],
                }
            ],
            "needs_review": [],
            "possible_blueprint_contracts": [],
        }
        rendered = render_markdown(report)

        self.assertIn("## Confirmed blueprints", rendered)
        self.assertIn("Aurora \\| MR", rendered)
        self.assertIn("Game.log:10", rendered)
        self.assertIn("## Possible blueprint contract rewards", rendered)

        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "report.md"
            write_report(path, report, "md")
            self.assertEqual(path.read_text(encoding="utf-8"), rendered)

    def test_load_starstrings_reads_title_and_possible_reward_bullets(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "global.ini"
            path.write_text(
                "Example_Contract_Title_001,P=Example Contract [BP]*\n"
                "Example_Contract_Desc_001,P=Details\\nPotential "
                "Blueprints</EM4>\\n<EM4>Awarded at higher rank</EM4>"
                "\\n- Aurora MR\\n- Aurora ES\n",
                encoding="utf-8",
            )

            contracts = load_starstrings(path)

        self.assertEqual(len(contracts), 1)
        self.assertEqual(contracts[0]["key"], "Example_Contract_Title_001")
        self.assertTrue(contracts[0]["shared_title"])
        self.assertEqual(
            contracts[0]["possible_rewards"], ["Aurora MR", "Aurora ES"]
        )

    def test_extract_possible_rewards_does_not_read_non_reward_text(self):
        self.assertEqual(
            extract_possible_rewards(
                "Potential Blueprints\\n- Aurora MR\\n"
                "- Aurora ES\\nAdditional contract notes"
            ),
            ["Aurora MR", "Aurora ES"],
        )

    def test_contract_matching_lists_possible_rewards_not_owned_blueprints(self):
        starstrings = [
            {
                "key": "Example_Contract_Title_001",
                "title": "Rookie Rank - Direct Small Cargo Haul",
                "normalized_title": "rookie rank direct small cargo haul",
                "title_pattern": None,
                "shared_title": False,
                "possible_rewards": ["Aurora MR"],
            }
        ]
        contract_events = {
            "rookie rank direct small cargo haul": [
                {
                    "title": "Rookie Rank - Direct Small Cargo Haul",
                    "shared_title": False,
                    "file": "Game.log",
                    "line": 2,
                    "timestamp": None,
                }
            ]
        }

        results = match_contract_events(
            contract_events,
            starstrings,
            {
                "aurora mr": [
                    {"uuid": "blueprint-id", "key": "bp", "name": "Aurora MR"}
                ]
            },
            Path("global.ini"),
        )

        self.assertEqual(results[0]["possible_rewards"][0]["name"], "Aurora MR")
        self.assertEqual(results[0]["possible_rewards"][0]["status"], "possible")
        self.assertEqual(
            results[0]["possible_rewards"][0]["catalog_matches"][0]["uuid"],
            "blueprint-id",
        )
        self.assertEqual(
            results[0]["localization_keys"], ["Example_Contract_Title_001"]
        )
        self.assertNotIn("uuid", results[0])

    def test_contract_matching_resolves_starstrings_mission_placeholders(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "global.ini"
            path.write_text(
                "Haul_Title_001,P=~mission(ReputationRank) Rank - Direct "
                "~mission(CargoGradeToken) Cargo Haul [BP]\n"
                "Haul_Desc_001,P=Potential Blueprints\\n- Aurora MR\n",
                encoding="utf-8",
            )
            starstrings = load_starstrings(path)

        results = match_contract_events(
            {
                "rookie rank direct small cargo haul": [
                    {
                        "title": "Rookie Rank - Direct Small Cargo Haul",
                        "shared_title": False,
                        "file": "Game.log",
                        "line": 2,
                        "timestamp": None,
                    }
                ]
            },
            starstrings,
            {},
            path,
        )

        self.assertTrue(results[0]["localization_matched"])
        self.assertEqual(
            results[0]["possible_rewards"][0]["name"], "Aurora MR"
        )

    def test_cli_scans_logs_and_writes_confirmed_match(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            game_dir = root / "LIVE"
            game_dir.mkdir()
            (game_dir / "Game.log").write_text(
                'Received Blueprint: Aurora MR: " [87]\n',
                encoding="utf-8",
            )
            catalog_path = root / "catalog.json"
            catalog_path.write_text(
                json.dumps(
                    [
                        {
                            "UUID": "known-id",
                            "Key": "known-key",
                            "Output": {"Name": "Aurora MR"},
                        }
                    ]
                ),
                encoding="utf-8",
            )
            output_path = root / "output" / "report.json"

            with patch(
                "sys.argv",
                [
                    "my_blueprints.py",
                    "--game-dir",
                    str(game_dir),
                    "--catalog",
                    str(catalog_path),
                    "--output",
                    str(output_path),
                ],
            ):
                self.assertEqual(main(), 0)

            report = json.loads(output_path.read_text(encoding="utf-8"))
            self.assertEqual(report["unique_notifications"], 1)
            self.assertEqual(
                report["confirmed_blueprints"][0]["uuid"], "known-id"
            )
            self.assertEqual(report["needs_review"], [])

    def test_cli_can_write_markdown_to_selected_output_directory(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            game_dir = root / "LIVE"
            game_dir.mkdir()
            (game_dir / "Game.log").write_text(
                'Received Blueprint: Aurora MR: " [87]\n',
                encoding="utf-8",
            )
            catalog_path = root / "catalog.json"
            catalog_path.write_text(
                json.dumps(
                    [
                        {
                            "UUID": "known-id",
                            "Key": "known-key",
                            "Output": {"Name": "Aurora MR"},
                        }
                    ]
                ),
                encoding="utf-8",
            )
            output_dir = root / "custom-output"

            with patch(
                "sys.argv",
                [
                    "my_blueprints.py",
                    "--game-dir",
                    str(game_dir),
                    "--catalog",
                    str(catalog_path),
                    "--output-dir",
                    str(output_dir),
                    "--format",
                    "md",
                ],
            ):
                self.assertEqual(main(), 0)

            output_path = output_dir / "my_blueprints.md"
            content = output_path.read_text(encoding="utf-8")
            self.assertIn("# My Blueprints", content)
            self.assertIn("Aurora MR", content)


if __name__ == "__main__":
    unittest.main()
