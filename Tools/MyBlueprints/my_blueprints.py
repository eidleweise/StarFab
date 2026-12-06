#!/usr/bin/env python3
"""Find blueprint notifications in local Star Citizen logs."""

import argparse
import difflib
import html
import json
import logging
import re
import sys
import tempfile
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

LOGGER = logging.getLogger(__name__)
RECEIVED_BLUEPRINT = re.compile(
    r"Received Blueprint:\s*(.*?)\s*:\s*\"\s*\[\d+\]"
)
ACCEPTED_CONTRACT = re.compile(
    r"Contract Accepted:\s*(.*?)\s*:\s*\"\s*\[\d+\]",
    re.IGNORECASE,
)
HTML_TAG = re.compile(r"<[^>]*>")
NON_WORD = re.compile(r"[^\w]+", re.UNICODE)
LOG_TIMESTAMP = re.compile(r"^<(\d{4}-\d{2}-\d{2}T[^>]+)>")
STARSTRINGS_TITLE_KEY = re.compile(r"^(?P<prefix>.*)_title(?P<index>_\d+)?$", re.I)
STARSTRINGS_DYNAMIC_TOKEN = re.compile(r"~mission\([^)]*\)", re.I)
STARSTRINGS_BP_MARKER = re.compile(r"\[BP\]\s*(?P<shared>\*)?", re.I)
MAX_SUGGESTIONS = 3
SUGGESTION_CUTOFF = 0.55


def normalize_name(value: str) -> str:
    """Normalize names for safe, exact comparison."""
    value = html.unescape(HTML_TAG.sub("", value))
    value = unicodedata.normalize("NFKC", value).casefold()
    value = re.sub(r"\s*\[bp\]\s*$", "", value)
    value = NON_WORD.sub(" ", value)
    return " ".join(value.split())


def parse_received_blueprint(line: str) -> str | None:
    """Return a blueprint name from a received-blueprint notification line."""
    if "Received Blueprint:" not in line or "UpdateNotificationItem" in line:
        return None
    cleaned = HTML_TAG.sub("", line)
    match = RECEIVED_BLUEPRINT.search(cleaned)
    if not match:
        return None
    name = re.sub(r"\s*\[BP\]\s*$", "", match.group(1)).strip()
    return name or None


def normalize_contract_title(value: str) -> str:
    """Normalize a contract title without its StarStrings marker."""
    value = STARSTRINGS_BP_MARKER.sub("", value)
    return normalize_name(value)


def parse_starstrings_contract(line: str) -> dict | None:
    """Read an accepted contract marked as a possible blueprint source."""
    if "UpdateNotificationItem" in line:
        return None
    cleaned = HTML_TAG.sub("", line)
    match = ACCEPTED_CONTRACT.search(cleaned)
    if not match:
        return None
    title = match.group(1).strip()
    marker = STARSTRINGS_BP_MARKER.search(title)
    if not marker:
        return None
    title = STARSTRINGS_BP_MARKER.sub("", title).strip()
    if not title:
        return None
    return {
        "title": title,
        "shared_title": bool(marker.group("shared")),
    }


def find_log_files(game_dir: Path) -> list[Path]:
    """Find Game.log and its backup logs."""
    current_log = game_dir / "Game.log"
    backup_dir = game_dir / "logbackups"
    files = []
    if current_log.is_file():
        files.append(current_log)
    else:
        LOGGER.warning("Game.log was not found: %s", current_log)
    if backup_dir.is_dir():
        files.extend(sorted(path for path in backup_dir.glob("*.log") if path.is_file()))
    if not files:
        raise FileNotFoundError(
            f"No Game.log or log backup files were found in {game_dir}"
        )
    return files


def scan_log_data(
    game_dir: Path, files: list[Path] | None = None
) -> tuple[dict[str, list[dict]], dict[str, list[dict]]]:
    """Find unique blueprint notifications and StarStrings contract clues."""
    if files is None:
        files = find_log_files(game_dir)
    events: dict[str, list[dict]] = {}
    contract_events: dict[str, list[dict]] = {}
    for file_index, path in enumerate(files, start=1):
        LOGGER.info("Scanning log %d/%d: %s", file_index, len(files), path.name)
        file_events = {}
        file_contract_events = {}
        with path.open(encoding="utf-8-sig", errors="replace") as log_file:
            for line_number, line in enumerate(log_file, start=1):
                name = parse_received_blueprint(line)
                timestamp_match = LOG_TIMESTAMP.match(line)
                evidence = {
                    "file": path.relative_to(game_dir).as_posix(),
                    "line": line_number,
                    "timestamp": timestamp_match.group(1)
                    if timestamp_match
                    else None,
                }
                if name is not None:
                    normalized = normalize_name(name)
                    if normalized and normalized not in file_events:
                        file_events[normalized] = {
                            "logged_name": name,
                            **evidence,
                        }

                contract = parse_starstrings_contract(line)
                if contract is not None:
                    normalized = normalize_contract_title(contract["title"])
                    if not normalized:
                        continue
                    existing = file_contract_events.get(normalized)
                    if existing is None:
                        file_contract_events[normalized] = {
                            **contract,
                            **evidence,
                        }
                    elif contract["shared_title"]:
                        existing["shared_title"] = True
        for normalized, event in file_events.items():
            events.setdefault(normalized, []).append(event)
        for normalized, event in file_contract_events.items():
            contract_events.setdefault(normalized, []).append(event)
    LOGGER.info(
        "Found %d unique received-blueprint notifications",
        len(events),
    )
    LOGGER.info(
        "Found %d unique StarStrings blueprint-contract clues",
        len(contract_events),
    )
    return events, contract_events


def scan_logs(game_dir: Path, files: list[Path] | None = None) -> dict[str, list[dict]]:
    """Find unique received-blueprint notifications in local logs."""
    events, _ = scan_log_data(game_dir, files)
    return events


def find_starstrings_file(game_dir: Path) -> Path | None:
    """Find a common installed StarStrings localization path."""
    candidates = (
        game_dir / "data" / "Localization" / "english" / "global.ini",
        game_dir / "Data" / "Localization" / "English" / "global.ini",
        game_dir / "data" / "Localization" / "English" / "global.ini",
        game_dir / "Data" / "Localization" / "english" / "global.ini",
    )
    return next((path for path in candidates if path.is_file()), None)


def _starstrings_title_pattern(value: str) -> re.Pattern | None:
    """Create a strict title matcher for literal text and mission placeholders."""
    value = html.unescape(HTML_TAG.sub("", value))
    value = STARSTRINGS_BP_MARKER.sub("", value)
    pieces = STARSTRINGS_DYNAMIC_TOKEN.split(value)
    if len(pieces) == 1:
        return None
    normalized_pieces = [normalize_name(piece) for piece in pieces]
    pattern = r".+?".join(re.escape(piece) for piece in normalized_pieces)
    return re.compile(rf"^{pattern}$")


def extract_possible_rewards(description: str) -> list[str]:
    """Extract explicitly listed rewards from a StarStrings description."""
    description = html.unescape(description).replace("\\n", "\n")
    description = re.sub(r"<br\s*/?>", "\n", description, flags=re.IGNORECASE)
    description = HTML_TAG.sub("", description)
    match = re.search(r"Potential Blueprints\b", description, re.IGNORECASE)
    if not match:
        return []

    section = description[match.end() :]
    lines = section.splitlines()
    rewards = []
    started = False
    for line in lines:
        line = line.strip()
        if line.startswith("- "):
            name = line[2:].strip()
            if name:
                rewards.append(name)
            started = True
        elif started and line:
            break
    return list(dict.fromkeys(rewards))


def load_starstrings(path: Path) -> list[dict]:
    """Load blueprint-marked contract titles and their listed reward names."""
    values = {}
    with path.open(encoding="utf-8-sig", errors="replace") as file:
        for line in file:
            if "=" not in line:
                continue
            key, value = line.rstrip("\r\n").split("=", 1)
            values[key.split(",", 1)[0].casefold()] = (key.split(",", 1)[0], value)

    contracts = []
    for key, title in values.values():
        key_match = STARSTRINGS_TITLE_KEY.fullmatch(key)
        marker = STARSTRINGS_BP_MARKER.search(title)
        if not key_match or not marker:
            continue
        prefix = key_match.group("prefix")
        index = key_match.group("index") or ""
        description_keys = (
            f"{prefix}_desc{index}".casefold(),
            f"{prefix}_description{index}".casefold(),
        )
        description = next(
            (values[description_key][1] for description_key in description_keys
             if description_key in values),
            "",
        )
        clean_title = STARSTRINGS_BP_MARKER.sub("", HTML_TAG.sub("", title)).strip()
        contracts.append(
            {
                "key": key,
                "title": clean_title,
                "normalized_title": normalize_contract_title(title),
                "title_pattern": _starstrings_title_pattern(title),
                "shared_title": bool(marker.group("shared")),
                "possible_rewards": extract_possible_rewards(description),
            }
        )
    return contracts


def match_contract_events(
    events: dict[str, list[dict]],
    starstrings: list[dict],
    catalog_index: dict[str, list[dict]],
    starstrings_path: Path | None,
) -> list[dict]:
    """Attach listed possible rewards to marked contract log evidence."""
    results = []
    for normalized, evidence in sorted(events.items()):
        matches = [
            contract
            for contract in starstrings
            if contract["normalized_title"] == normalized
            or (
                contract["title_pattern"]
                and contract["title_pattern"].fullmatch(normalized)
            )
        ]
        rewards_by_name = {}
        for contract in matches:
            for name in contract["possible_rewards"]:
                rewards_by_name.setdefault(name, None)

        possible_rewards = []
        for name in sorted(rewards_by_name, key=str.casefold):
            candidates = catalog_index.get(normalize_name(name), [])
            possible_rewards.append(
                {
                    "name": name,
                    "status": "possible",
                    "catalog_matches": candidates,
                }
            )
        shared_title_warning = any(
            event["shared_title"] for event in evidence
        ) or any(contract["shared_title"] for contract in matches)
        results.append(
            {
                "contract_title": evidence[0]["title"],
                "starstrings_marker": "[BP]*" if shared_title_warning else "[BP]",
                "shared_title_warning": shared_title_warning,
                "localization_matched": bool(matches),
                "localization_keys": sorted({contract["key"] for contract in matches}),
                "starstrings_file": (
                    starstrings_path.name if starstrings_path else None
                ),
                "possible_rewards": possible_rewards,
                "evidence": evidence,
            }
        )
    return results


def load_catalog(path: Path) -> dict[str, list[dict]]:
    """Index catalog output names by their normalized form."""
    with path.open(encoding="utf-8") as catalog_file:
        catalog = json.load(catalog_file)
    if not isinstance(catalog, list):
        raise ValueError("The blueprint catalog must be a JSON list")

    index: dict[str, list[dict]] = {}
    for row_number, blueprint in enumerate(catalog, start=1):
        if not isinstance(blueprint, dict):
            raise ValueError(f"Catalog row {row_number} must be a JSON object")
        output = blueprint.get("Output")
        if not isinstance(output, dict):
            continue
        name = output.get("Name")
        guid = blueprint.get("UUID")
        key = blueprint.get("Key")
        if not isinstance(name, str) or not name.strip():
            continue
        if not isinstance(guid, str) or not guid:
            raise ValueError(f"Catalog row {row_number} has no blueprint UUID")
        candidate = {
            "uuid": guid,
            "key": key if isinstance(key, str) else "",
            "name": name,
        }
        index.setdefault(normalize_name(name), []).append(candidate)
    if not index:
        raise ValueError("The blueprint catalog has no named blueprint outputs")
    return index


def match_events(
    events: dict[str, list[dict]], catalog_index: dict[str, list[dict]]
) -> tuple[list[dict], list[dict]]:
    """Match exact names and mark all uncertain names for user review."""
    catalog_names = sorted(catalog_index)
    confirmed = []
    review = []
    for normalized, evidence in sorted(events.items()):
        logged_name = evidence[0]["logged_name"]
        candidates = catalog_index.get(normalized, [])
        unique_candidates = {candidate["uuid"]: candidate for candidate in candidates}

        if len(unique_candidates) == 1:
            candidate = next(iter(unique_candidates.values()))
            confirmed.append(
                {
                    "uuid": candidate["uuid"],
                    "key": candidate["key"],
                    "name": candidate["name"],
                    "logged_name": logged_name,
                    "match": "exact_normalized_name",
                    "evidence": evidence,
                }
            )
            continue

        if len(unique_candidates) > 1:
            suggestions = sorted(
                unique_candidates.values(), key=lambda candidate: candidate["key"]
            )
            reason = "multiple_catalog_matches"
        else:
            close_names = difflib.get_close_matches(
                normalized,
                catalog_names,
                n=MAX_SUGGESTIONS,
                cutoff=SUGGESTION_CUTOFF,
            )
            suggestions = []
            seen = set()
            for close_name in close_names:
                for candidate in catalog_index[close_name]:
                    if candidate["uuid"] not in seen:
                        seen.add(candidate["uuid"])
                        suggestions.append(candidate)
            reason = "no_exact_catalog_match"

        review.append(
            {
                "logged_name": logged_name,
                "reason": reason,
                "suggestions": suggestions,
                "evidence": evidence,
            }
        )
    return confirmed, review


def markdown_cell(value: object) -> str:
    """Escape a value for use in a Markdown table cell."""
    text = "" if value is None else str(value)
    return text.replace("\\", "\\\\").replace("|", "\\|").replace("\n", " ")


def render_markdown(report: dict) -> str:
    """Render the report as a readable Markdown document."""
    confirmed = report["confirmed_blueprints"]
    review = report["needs_review"]
    contracts = report["possible_blueprint_contracts"]
    lines = [
        "# My Blueprints",
        "",
        f"- Generated: {report['generated_at']}",
        f"- Log files scanned: {report['log_files_scanned']}",
        f"- Unique received blueprint names: {report['unique_notifications']}",
        f"- Confirmed blueprints: {len(confirmed)}",
        f"- Names needing review: {len(review)}",
        f"- Possible blueprint contracts: {len(contracts)}",
        "",
        "> Contract rewards are possibilities. They do not confirm blueprint ownership.",
        "",
        "## Confirmed blueprints",
        "",
    ]
    if confirmed:
        lines.extend(
            [
                "| Blueprint | UUID | Received name | Log evidence |",
                "|---|---|---|---|",
            ]
        )
        for item in confirmed:
            evidence = ", ".join(
                f"{entry['file']}:{entry['line']}" for entry in item["evidence"]
            )
            lines.append(
                "| "
                + " | ".join(
                    markdown_cell(value)
                    for value in (
                        item["name"],
                        item["uuid"],
                        item["logged_name"],
                        evidence,
                    )
                )
                + " |"
            )
    else:
        lines.append("No confirmed blueprint receipts were found.")

    lines.extend(["", "## Names needing review", ""])
    if review:
        lines.extend(["| Logged name | Reason | Suggestions | Log evidence |", "|---|---|---|---|"])
        for item in review:
            suggestions = ", ".join(
                candidate["name"] for candidate in item["suggestions"]
            )
            evidence = ", ".join(
                f"{entry['file']}:{entry['line']}" for entry in item["evidence"]
            )
            lines.append(
                "| "
                + " | ".join(
                    markdown_cell(value)
                    for value in (
                        item["logged_name"],
                        item["reason"],
                        suggestions or "None",
                        evidence,
                    )
                )
                + " |"
            )
    else:
        lines.append("No received blueprint names need review.")

    lines.extend(["", "## Possible blueprint contract rewards", ""])
    if contracts:
        for contract in contracts:
            marker = contract.get("starstrings_marker", "[BP]")
            warning = (
                " **Shared title: reward may not apply to this contract.**"
                if contract["shared_title_warning"]
                else ""
            )
            lines.extend(
                [
                    f"### {markdown_cell(contract['contract_title'])} `{marker}`",
                    "",
                    f"Localization matched: {'Yes' if contract['localization_matched'] else 'No'}."
                    + warning,
                ]
            )
            if contract["localization_keys"]:
                lines.append(
                    "Localization keys: "
                    + ", ".join(f"`{key}`" for key in contract["localization_keys"])
                    + "."
                )
            if contract["possible_rewards"]:
                lines.extend(["", "| Possible reward | Catalog match |", "|---|---|"])
                for reward in contract["possible_rewards"]:
                    matches = ", ".join(
                        candidate["name"] for candidate in reward["catalog_matches"]
                    )
                    lines.append(
                        f"| {markdown_cell(reward['name'])} | "
                        f"{markdown_cell(matches or 'No exact catalog match')} |"
                    )
            else:
                lines.extend(["", "No reward list was found for this contract title."])
            evidence = ", ".join(
                f"{entry['file']}:{entry['line']}" for entry in contract["evidence"]
            )
            lines.extend(["", f"Log evidence: {markdown_cell(evidence)}.", ""])
    else:
        lines.append("No StarStrings blueprint-contract clues were found.")

    return "\n".join(lines).rstrip() + "\n"


def write_report(path: Path, report: dict, output_format: str = "json") -> None:
    """Write a report without leaving a partial output file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if output_format == "json":
        content = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    elif output_format == "md":
        content = render_markdown(report)
    else:
        raise ValueError(f"Unsupported report format: {output_format}")
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as file:
            temporary_path = Path(file.name)
            file.write(content)
        temporary_path.replace(path)
    finally:
        if temporary_path:
            temporary_path.unlink(missing_ok=True)


def main() -> int:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--game-dir",
        required=True,
        type=Path,
        help="Star Citizen LIVE folder that contains Game.log and logbackups",
    )
    cli.add_argument(
        "--catalog",
        type=Path,
        default=Path(__file__).resolve().parents[1]
        / "BlueprintExtractor"
        / "blueprints"
        / "blueprints.json",
        help="Blueprint catalog JSON from the BlueprintExtractor tool",
    )
    cli.add_argument(
        "--star-strings",
        type=Path,
        help="Path to StarStrings global.ini (auto-detected in the LIVE folder)",
    )
    cli.add_argument(
        "--output",
        type=Path,
        help="Path for the report file; overrides --output-dir",
    )
    cli.add_argument(
        "--output-dir",
        type=Path,
        default=Path(__file__).resolve().parent / "output",
        help="Directory for the report (default: Tools/MyBlueprints/output)",
    )
    cli.add_argument(
        "--format",
        choices=("json", "md"),
        help="Report format (default: inferred from --output, otherwise json)",
    )
    args = cli.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(levelname)s: %(message)s",
        stream=sys.stderr,
    )
    try:
        game_dir = args.game_dir.expanduser().resolve()
        catalog_path = args.catalog.expanduser().resolve()
        output_format = args.format or (
            "md"
            if args.output and args.output.suffix.casefold() == ".md"
            else "json"
        )
        output_path = (
            args.output.expanduser().resolve()
            if args.output
            else (
                args.output_dir.expanduser().resolve()
                / f"my_blueprints.{output_format}"
            )
        )
        starstrings_path = (
            args.star_strings.expanduser().resolve()
            if args.star_strings
            else find_starstrings_file(game_dir)
        )
        if not game_dir.is_dir():
            raise NotADirectoryError(f"Game folder not found: {game_dir}")
        if not catalog_path.is_file():
            raise FileNotFoundError(
                f"Blueprint catalog not found: {catalog_path}. "
                "Run the BlueprintExtractor tool first or set --catalog."
            )
        log_files = find_log_files(game_dir)
        if output_path == catalog_path or output_path.is_relative_to(game_dir):
            raise ValueError("Output must not replace the catalog or a game log")
        if args.star_strings and (
            starstrings_path is None or not starstrings_path.is_file()
        ):
            raise FileNotFoundError(
                f"StarStrings localization file not found: {starstrings_path}"
            )
        events, contract_events = scan_log_data(game_dir, log_files)
        catalog_index = load_catalog(catalog_path)
        confirmed, review = match_events(events, catalog_index)
        starstrings = (
            load_starstrings(starstrings_path) if starstrings_path else []
        )
        possible_contracts = match_contract_events(
            contract_events,
            starstrings,
            catalog_index,
            starstrings_path,
        )
        report = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "source": "local_game_logs",
            "log_files_scanned": len(log_files),
            "unique_notifications": len(events),
            "confirmed_blueprints": confirmed,
            "needs_review": review,
            "possible_blueprint_contracts": possible_contracts,
        }
        write_report(output_path, report, output_format)
    except (OSError, ValueError, json.JSONDecodeError) as error:
        LOGGER.error("%s", error)
        return 1

    LOGGER.info(
        "Found %d exact catalog matches, %d names that need review, and "
        "%d possible blueprint contracts.",
        len(confirmed),
        len(review),
        len(possible_contracts),
    )
    if not starstrings_path:
        LOGGER.info(
            "StarStrings localization was not found. Contract reward lists are unavailable."
        )
    LOGGER.info("Saved results to %s", output_path)
    if review:
        LOGGER.warning(
            "Do not treat names that need review as confirmed blueprint ownership."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
