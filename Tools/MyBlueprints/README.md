# MyBlueprints

This tool reads local Star Citizen log files. It does not send log data to a server.

## Requirements

* Install `uv`.
* Use Python 3.11 or later.
* Create a blueprint catalog with `Tools/BlueprintExtractor/` first.

## Run

On Linux or macOS, run:

```text
Tools/MyBlueprints/runMe.sh --game-dir "/path/to/StarCitizen/LIVE"
```

On Windows, run:

```text
Tools\MyBlueprints\runMe.bat --game-dir "C:\path\to\StarCitizen\LIVE"
```

The tool reads `Game.log` and the `.log` files in `logbackups/`. It compares received blueprint names with `Tools/BlueprintExtractor/blueprints/blueprints.json`.

If StarStrings is installed, the tool reads its `data/Localization/english/global.ini` file. It finds accepted contracts with the `[BP]` marker and reads possible blueprint names from matching contract descriptions. It also checks common Windows-style folder capitalization.

The default report is `Tools/MyBlueprints/output/my_blueprints.json`. Exact catalog matches from `Received Blueprint` log entries are listed as confirmed. Other received names need review. StarStrings contract rewards are listed separately as possible rewards. A contract marker or possible reward does not confirm that you own a blueprint. Titles marked `[BP]*` also carry a shared-title warning.

Use `--format md` to save a Markdown report at `Tools/MyBlueprints/output/my_blueprints.md`. JSON is the default format. The format is inferred from an explicitly named `.md` output file unless you set `--format`.

Use `--catalog` to select another catalog file. Use `--output-dir` to choose another output directory. Use `--output` to choose an exact report file path; this overrides `--output-dir`.
Use `--star-strings` to select a different StarStrings `global.ini` file. The tool detects the usual LIVE-folder path automatically.

For the local Linux game folder, run `Tools/MyBlueprints/runMeBen.sh`.
