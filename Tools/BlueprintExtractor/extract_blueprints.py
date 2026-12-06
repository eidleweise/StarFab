#!/usr/bin/env python3
"""Extract and parse blueprint data from a local Star Citizen game install."""

import argparse
import hashlib
import io
import json
import logging
import platform
import queue
import re
import shutil
import subprocess
import sys
import threading
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path

if __package__:
    from .blueprint_parser import parse_blueprints
else:
    from blueprint_parser import parse_blueprints

UNP4K_MANIFEST_PATH = Path(__file__).with_name("unp4k.json")
UNP4K_RELEASE_API = "https://api.github.com/repos/dolkensp/unp4k/releases/latest"
UNP4K_ARCHIVE_PREFIXES = {
    ("Linux", "arm64"): "unp4k-linux-arm64-",
    ("Linux", "x64"): "unp4k-linux-x64-",
    ("Darwin", "arm64"): "unp4k-osx-arm64-",
    ("Darwin", "x64"): "unp4k-osx-x64-",
    ("Windows", "arm64"): "unp4k-win-arm64-",
    ("Windows", "x64"): "unp4k-win-x64-",
    ("Windows", "x86"): "unp4k-win-x86-",
}
MAX_ARCHIVE_SIZE = 50 * 1024 * 1024
MAX_EXECUTABLE_SIZE = 100 * 1024 * 1024
LOGGER = logging.getLogger(__name__)


def find_unp4k(requested: str | None) -> str:
    """Find unp4k by path or by command name on the current system."""
    if requested:
        candidate = Path(requested).expanduser()
        if candidate.is_file():
            return str(candidate.resolve())
        found = shutil.which(requested)
        if found:
            return found
        raise FileNotFoundError(f"Cannot find unp4k: {requested}")

    names = (
        ("unp4k.exe", "unp4k")
        if platform.system() == "Windows"
        else ("unp4k", "unp4k.exe")
    )
    for name in names:
        found = shutil.which(name)
        if found:
            return found

    raise FileNotFoundError(
        "Cannot find unp4k. Add it to PATH or set --unp4k to its file path."
    )


def fetch_unp4k_manifest() -> dict:
    """Fetch and validate the latest official release details."""
    request = urllib.request.Request(
        UNP4K_RELEASE_API,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "StarFab-BlueprintExtractor",
        },
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        release = json.load(response)

    version = release.get("tag_name", "")
    if not isinstance(version, str) or not re.fullmatch(r"v\d+\.\d+\.\d+", version):
        raise RuntimeError("The GitHub release has an invalid version tag")

    assets_by_name = {
        asset.get("name"): asset
        for asset in release.get("assets", [])
        if isinstance(asset, dict) and isinstance(asset.get("name"), str)
    }
    assets = {}
    for (system, architecture), prefix in UNP4K_ARCHIVE_PREFIXES.items():
        name = f"{prefix}{version}.zip"
        asset = assets_by_name.get(name)
        if asset is None:
            continue
        url = asset.get("browser_download_url")
        digest = asset.get("digest")
        if (
            not isinstance(url, str)
            or not url.startswith(
                f"https://github.com/dolkensp/unp4k/releases/download/{version}/"
            )
            or not isinstance(digest, str)
            or not re.fullmatch(r"sha256:[0-9a-fA-F]{64}", digest)
        ):
            raise RuntimeError(f"The GitHub release has invalid metadata for {name}")
        assets[f"{system}-{architecture}"] = {
            "name": name,
            "url": url,
            "sha256": digest.removeprefix("sha256:").lower(),
        }

    if not assets:
        raise RuntimeError("The GitHub release has no supported unp4k archives")

    return {
        "version": version,
        "release_url": f"https://github.com/dolkensp/unp4k/releases/tag/{version}",
        "assets": assets,
    }


def save_unp4k_manifest(manifest: dict, manifest_path: Path) -> None:
    """Write release details atomically."""
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = manifest_path.with_name(f".{manifest_path.name}.tmp")
    try:
        temporary_path.write_text(
            json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
        )
        temporary_path.replace(manifest_path)
    finally:
        temporary_path.unlink(missing_ok=True)


def update_unp4k_manifest(manifest_path: Path | None = None) -> str:
    """Fetch the latest official release and save its URLs and SHA-256 hashes."""
    manifest_path = manifest_path or UNP4K_MANIFEST_PATH
    manifest = fetch_unp4k_manifest()
    save_unp4k_manifest(manifest, manifest_path)
    return manifest["version"]


def ensure_current_unp4k_manifest(manifest_path: Path | None = None) -> dict:
    """Create or refresh the manifest when it is missing, invalid, or outdated."""
    manifest_path = manifest_path or UNP4K_MANIFEST_PATH
    current_manifest = None
    try:
        current_manifest = load_unp4k_manifest(manifest_path)
    except (OSError, ValueError) as error:
        LOGGER.info("Will generate unp4k release details: %s", error)

    latest_manifest = fetch_unp4k_manifest()
    if current_manifest == latest_manifest:
        return current_manifest

    save_unp4k_manifest(latest_manifest, manifest_path)
    if current_manifest:
        LOGGER.info(
            "Updated unp4k release details from %s to %s",
            current_manifest["version"],
            latest_manifest["version"],
        )
    else:
        LOGGER.info(
            "Generated unp4k release details for %s in %s",
            latest_manifest["version"],
            manifest_path,
        )
    return latest_manifest
    return version


def load_unp4k_manifest(manifest_path: Path | None = None) -> dict:
    """Load and check the local release manifest before using its download data."""
    manifest_path = manifest_path or UNP4K_MANIFEST_PATH
    with manifest_path.open(encoding="utf-8") as file:
        manifest = json.load(file)
    if not isinstance(manifest, dict):
        raise ValueError(f"Invalid unp4k manifest in {manifest_path}")
    version = manifest.get("version")
    if not isinstance(version, str) or not re.fullmatch(r"v\d+\.\d+\.\d+", version):
        raise ValueError(f"Invalid unp4k version in {manifest_path}")
    if not isinstance(manifest.get("assets"), dict):
        raise ValueError(f"Invalid unp4k assets in {manifest_path}")
    return manifest


def download_unp4k() -> str:
    """Download the release in the local manifest and verify its archive hash."""
    system = platform.system()
    machine = platform.machine().lower()
    if machine in {"x86_64", "amd64"}:
        architecture = "x64"
    elif machine in {"aarch64", "arm64"}:
        architecture = "arm64"
    elif system == "Windows" and machine in {"x86", "i386", "i686"}:
        architecture = "x86"
    else:
        raise RuntimeError(f"No unp4k release is available for {system} {machine}")

    manifest = ensure_current_unp4k_manifest()
    release = manifest["assets"].get(f"{system}-{architecture}")
    if release is None:
        raise RuntimeError(f"No unp4k release is available for {system} {architecture}")

    version = manifest["version"]
    if not isinstance(release, dict):
        raise ValueError("The unp4k manifest contains invalid release details")
    expected_hash = release.get("sha256")
    url = release.get("url")
    if (
        not isinstance(expected_hash, str)
        or not re.fullmatch(r"[0-9a-f]{64}", expected_hash)
        or not isinstance(url, str)
        or not url.startswith(
            f"https://github.com/dolkensp/unp4k/releases/download/{version}/"
        )
    ):
        raise ValueError("The unp4k manifest contains invalid download details")
    install_dir = Path(__file__).parent / ".tools" / f"unp4k-{version}"
    executable_name = "unp4k.exe" if system == "Windows" else "unp4k"
    executable = install_dir / executable_name
    if executable.is_file():
        return str(executable)

    request = urllib.request.Request(url, headers={"User-Agent": "StarFab-BlueprintExtractor"})
    with urllib.request.urlopen(request, timeout=60) as response:
        archive_data = response.read(MAX_ARCHIVE_SIZE + 1)
    if len(archive_data) > MAX_ARCHIVE_SIZE:
        raise RuntimeError("The unp4k release archive is larger than the allowed limit")
    if hashlib.sha256(archive_data).hexdigest() != expected_hash:
        raise RuntimeError("The unp4k release archive failed its SHA-256 check")

    try:
        with zipfile.ZipFile(io.BytesIO(archive_data)) as archive:
            matches = [
                info for info in archive.infolist()
                if Path(info.filename).name.casefold() == executable_name.casefold()
                and not info.is_dir()
            ]
            if len(matches) != 1:
                raise RuntimeError("The unp4k archive does not contain one expected executable")
            executable_info = matches[0]
            if executable_info.file_size > MAX_EXECUTABLE_SIZE:
                raise RuntimeError("The unp4k executable is larger than the allowed limit")
            executable_data = archive.read(executable_info)
    except zipfile.BadZipFile as error:
        raise RuntimeError("The unp4k release is not a valid ZIP archive") from error

    install_dir.mkdir(parents=True, exist_ok=True)
    temporary_executable = install_dir / f".{executable_name}.tmp"
    try:
        temporary_executable.write_bytes(executable_data)
        if system != "Windows":
            temporary_executable.chmod(0o755)
        temporary_executable.replace(executable)
    finally:
        temporary_executable.unlink(missing_ok=True)

    print(f"Downloaded unp4k {version} to {executable}", file=sys.stderr)
    return str(executable)


def find_extracted_file(root: Path, name: str, english: bool = False) -> Path | None:
    """Find an extracted file, and select the English file when requested."""
    matches = sorted(
        path
        for path in root.rglob("*")
        if path.is_file()
        and path.name.casefold() == name.casefold()
        and (not english or "english" in {part.casefold() for part in path.parts})
    )
    return matches[0] if matches else None


def run_command(
    command: list[str],
    cwd: Path,
    timeout: float,
    description: str,
) -> None:
    """Run a tool without a shell and log its output as it runs."""
    try:
        process = subprocess.Popen(
            command,
            cwd=cwd,
            text=True,
            encoding="utf-8",
            errors="replace",
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            bufsize=1,
        )
    except OSError as error:
        raise RuntimeError(f"Could not start {description}: {error}") from error

    output_lines: queue.Queue[str | None] = queue.Queue()

    def read_output() -> None:
        assert process.stdout is not None
        try:
            for line in process.stdout:
                output_lines.put(line.rstrip())
        finally:
            output_lines.put(None)

    reader = threading.Thread(target=read_output, daemon=True)
    reader.start()
    deadline = time.monotonic() + timeout
    output_finished = False
    last_output: list[str] = []
    while not output_finished or process.poll() is None:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            process.kill()
            process.wait()
            reader.join()
            if process.stdout:
                process.stdout.close()
            raise RuntimeError(f"{description} timed out after {timeout:g} seconds")

        try:
            line = output_lines.get(timeout=min(0.1, remaining))
        except queue.Empty:
            continue

        if line is None:
            output_finished = True
        elif line:
            last_output.append(line)
            del last_output[:-20]
            LOGGER.info("%s: %s", description, line)

    return_code = process.wait()
    reader.join()
    if process.stdout:
        process.stdout.close()
    if return_code:
        detail = "\n".join(last_output)
        raise RuntimeError(
            f"{description} failed with exit code {return_code}: "
            f"{detail or 'No tool output'}"
        )
    LOGGER.info("%s: complete", description)


def extract_blueprints(
    p4k: Path,
    unp4k: str,
    output: Path,
    timeout: float,
) -> bool:
    """Extract game files, parse blueprints, and write JSON output.

    Return True when an English global.ini file is available.
    """
    if not p4k.is_file():
        raise FileNotFoundError(f"Cannot find Data.p4k: {p4k}")

    p4k = p4k.resolve()
    output = output.resolve()
    if output == p4k:
        raise ValueError("Output must not replace the game data file")
    output.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="starfab-blueprints-") as temp_dir:
        work = Path(temp_dir)
        files_to_extract = ("Game2.dcb", "global.ini")
        for index, item in enumerate(files_to_extract, start=1):
            LOGGER.info(
                "Extracting %s (%d/%d). This can take a few minutes.",
                item,
                index,
                len(files_to_extract),
            )
            run_command(
                [unp4k, str(p4k), item],
                work,
                timeout,
                f"Extract {item}",
            )

        dcb = find_extracted_file(work, "Game2.dcb")
        if dcb is None:
            raise FileNotFoundError("unp4k did not extract Game2.dcb")

        english_ini = find_extracted_file(work, "global.ini", english=True)
        LOGGER.info("Parsing the extracted game data.")
        data = parse_blueprints(dcb, english_ini)
        if not isinstance(data, list):
            raise ValueError("The blueprint parser must return a JSON list")

        temporary_output = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=output.parent,
                prefix=f".{output.name}.",
                suffix=".tmp",
                delete=False,
            ) as file:
                temporary_output = Path(file.name)
                json.dump(data, file, ensure_ascii=False, separators=(",", ":"))
                file.write("\n")
            temporary_output.replace(output)
        finally:
            if temporary_output:
                temporary_output.unlink(missing_ok=True)

        return english_ini is not None


def main() -> int:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--p4k", type=Path, help="Path to Star Citizen Data.p4k"
    )
    cli.add_argument(
        "--output", type=Path, help="Path for the blueprint JSON"
    )
    cli.add_argument(
        "--log-file",
        type=Path,
        help="Write detailed progress and tool output to this file",
    )
    cli.add_argument(
        "--update_unp4k",
        "--update-unp4k",
        action="store_true",
        help="Force-update unp4k release details from GitHub",
    )
    cli.add_argument("--unp4k", help="Path or command name for the unp4k tool")
    cli.add_argument(
        "--no-download-unp4k",
        action="store_true",
        help="Do not download unp4k when it is not found",
    )
    cli.add_argument("--timeout", type=float, default=900, help="Tool timeout in seconds")
    cli.add_argument("--force", action="store_true", help="Replace an existing output file")
    args = cli.parse_args()

    try:
        console_handler = logging.StreamHandler(sys.stderr)
        console_handler.setLevel(logging.INFO)
        console_handler.setFormatter(logging.Formatter("%(levelname)s: %(message)s"))
        root_logger = logging.getLogger()
        root_logger.setLevel(logging.DEBUG)
        root_logger.addHandler(console_handler)
        if args.log_file:
            log_file = args.log_file.expanduser()
            log_file.parent.mkdir(parents=True, exist_ok=True)
            file_handler = logging.FileHandler(log_file, encoding="utf-8")
            file_handler.setLevel(logging.DEBUG)
            file_handler.setFormatter(
                logging.Formatter(
                    "%(asctime)s %(levelname)s %(name)s: %(message)s"
                )
            )
            root_logger.addHandler(file_handler)
            LOGGER.info("Writing detailed logs to %s", log_file)

        if args.update_unp4k:
            version = update_unp4k_manifest()
            LOGGER.info("Updated unp4k details to %s in %s", version, UNP4K_MANIFEST_PATH)
            return 0
        if not args.p4k or not args.output:
            cli.error("--p4k and --output are required for extraction")

        if args.timeout <= 0:
            raise ValueError("Timeout must be greater than zero")

        args.p4k = args.p4k.expanduser()
        args.output = args.output.expanduser()

        if args.output.resolve() == args.p4k.resolve():
            raise ValueError("Output must not replace the game data file")
        if args.output.exists() and not args.force:
            raise FileExistsError(
                f"Output exists: {args.output}. Use --force to replace it."
            )
        if not args.p4k.is_file():
            raise FileNotFoundError(f"Cannot find Data.p4k: {args.p4k}")
        try:
            unp4k = find_unp4k(args.unp4k)
        except FileNotFoundError:
            if args.unp4k or args.no_download_unp4k:
                raise
            unp4k = download_unp4k()

        has_english_names = extract_blueprints(
            args.p4k,
            unp4k,
            args.output,
            args.timeout,
        )
    except (FileNotFoundError, FileExistsError, RuntimeError, ValueError, OSError) as error:
        LOGGER.error("%s", error)
        return 1

    if not has_english_names:
        LOGGER.warning("English global.ini was not found. Names may use internal keys.")
    LOGGER.info("Blueprint data saved to %s", args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
