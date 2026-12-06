# Blueprint Extractor

This tool reads blueprint data from a local Star Citizen `Data.p4k` file. It writes the data to a JSON catalog. The tool does not upload the game data.

## Requirements

* Install `uv`.
* Use Python 3.11 or later.
* Keep `blueprint_parser.py`, `datacore.py`, `LICENSE`, and `NOTICE` in this folder.

The launch scripts create a virtual environment in `.venv/` and install the requirements. The tool currently uses Python standard libraries.

## Run on Linux or macOS

```text
Tools/BlueprintExtractor/runMe.sh \
  --p4k "/path/to/StarCitizen/LIVE/Data.p4k" \
  --output "Tools/BlueprintExtractor/blueprints/blueprints.json"
```

## Run on Windows

```text
Tools\BlueprintExtractor\runMe.bat --p4k "C:\path\to\StarCitizen\LIVE\Data.p4k" --output "Tools\BlueprintExtractor\blueprints\blueprints.json"
```

The scripts use `unp4k` from `PATH` when it is available. If the tool is not available, the extractor downloads it from the official release. It saves the release version, download links, and SHA-256 hashes in `unp4k.json`. It creates this file when it is missing and updates it when the official release changes. The extractor checks the archive hash before it runs `unp4k`.

The downloaded `unp4k` tool is stored in `.tools/`. Use `--unp4k` to set another file path or command name. Use `--no-download-unp4k` to stop the extractor from downloading it.

## Output and progress

The extractor writes a JSON list of blueprints to the path that you set with `--output`. It does not replace an existing output file unless you use `--force`.

The extractor reports the files that it extracts and when parsing starts and ends. It can also show progress messages from `unp4k`. The tool does not provide a percentage.

Use `--log-file "/path/to/extractor.log"` to save detailed logs. Do not share logs without checking them for private information.

Use `--timeout 900` to set the maximum time in seconds for each `unp4k` command. The default is 900 seconds.

## Update unp4k details

To force an update of `unp4k.json`, run:

```text
Tools/BlueprintExtractor/runMe.sh --update_unp4k
```

On Windows, run:

```text
Tools\BlueprintExtractor\runMe.bat --update_unp4k
```

This command fetches the latest supported release details from the official `unp4k` GitHub release. It does not extract a blueprint catalog.

## Personal launcher

On the configured Linux system, run:

```text
Tools/BlueprintExtractor/runMeBen.sh
```

This launcher uses the local `Data.p4k` path and writes the catalog to `Tools/BlueprintExtractor/blueprints/blueprints.json`. It also replaces that output and writes detailed logs to `Tools/BlueprintExtractor/logs/extractor.log`.

## Parser and license

The local parser is adapted from [SC Blueprint Tracker](https://github.com/Shogy-hr/sc-blueprint-tracker). Keep its `LICENSE` and `NOTICE` files with the parser. Review them before you host or distribute this code. A hosted copy must credit ShoGy-HR and link to the reference project.

The `unp4k` program is a separate tool. Review its MIT License before you distribute it.

The parser omits dismantle returns for ingredients in a partial-choice group. It stops with an error if it cannot find dismantle settings. It does not report guessed dismantle values.
