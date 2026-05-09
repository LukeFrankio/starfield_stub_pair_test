"""Generate empty Starfield small-master / BA2 stub pairs and package them with 7-Zip.

This script emits minimal, standalone Starfield-compatible placeholder assets:

- ``<name>.esm`` as a small master (full master flag + Starfield small flag)
- ``<name> - Main.ba2`` as an empty general BA2 archive
- optional ``<name>.7z`` packages containing each matching pair

The plugin/archive linkage follows the community-standard Starfield naming rule:
a loaded plugin named ``Example.esm`` will auto-discover ``Example - Main.ba2``.
The script therefore generates ``.esm`` files, not ``.esp`` files, because
Starfield expects released in-game plugins to be masters.
"""

import argparse
import shutil
import struct
import subprocess
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

TES4_FLAG_MASTER: Final[int] = 0x00000001
TES4_FLAG_SMALL_MASTER: Final[int] = 0x00000100
STARFIELD_RECORD_VERSION: Final[int] = 0x022F
STARFIELD_PLUGIN_VERSION: Final[float] = 0.96
STARFIELD_NEXT_OBJECT_ID: Final[int] = 0x00000001
STARFIELD_BA2_GENERAL_VERSION: Final[int] = 2
STARFIELD_BA2_GENERAL_TYPE: Final[bytes] = b"GNRL"
STARFIELD_BA2_HEADER_UNKNOWN_0: Final[int] = 0
STARFIELD_BA2_HEADER_UNKNOWN_1: Final[int] = 0
DEFAULT_COUNT: Final[int] = 256
DEFAULT_PREFIX: Final[str] = "Stub"
DEFAULT_AUTHOR: Final[str] = "Generated"
DEFAULT_DESCRIPTION: Final[str] = "Empty Starfield small-master stub"
DEFAULT_MAIN_LABEL: Final[str] = "Main"
DEFAULT_PACKAGES_DIRECTORY_NAME: Final[str] = "packages"
DEFAULT_PLUGINS_TXT_SNIPPET_NAME: Final[str] = "plugins.txt.snippet"


type SevenZipPath = str | None


@dataclass(frozen=True, slots=True)
class PairSpec:
    """Describe one generated plugin/archive/package trio.

    ✨ PURE DATA ✨

    Attributes:
        base_name: Base file stem used by the plugin, BA2, and 7z package.
        plugin_filename: Plugin filename relative to the output directory.
        archive_filename: BA2 filename relative to the output directory.
        package_filename: 7z package filename relative to the packages directory.
    """

    base_name: str
    plugin_filename: str
    archive_filename: str
    package_filename: str


@dataclass(frozen=True, slots=True)
class GenerationConfig:
    """Hold immutable generation settings.

    ✨ PURE DATA ✨

    Attributes:
        output_directory: Destination directory for loose generated files.
        prefix: Prefix used for numbered base names.
        count: Number of stub pairs to create.
        start_index: Starting numeric suffix.
        digits: Zero-padding width for generated numeric suffixes.
        create_packages: Whether to invoke 7-Zip for per-pair ``.7z`` packages.
        keep_loose_files: Whether to retain the loose ``.esm`` and ``.ba2`` files.
        write_plugins_txt_snippet: Whether to emit a ``plugins.txt`` snippet.
        seven_zip_executable: Executable path or command name for 7-Zip.
        author: ``CNAM`` value written into the plugin header.
        description: ``SNAM`` value written into the plugin header.
        main_label: ``BNAM`` value written into the plugin header.
        packages_directory_name: Subdirectory used for 7z output.
        plugins_txt_snippet_name: Output filename for the plugins snippet.
    """

    output_directory: Path
    prefix: str
    count: int
    start_index: int
    digits: int
    create_packages: bool
    keep_loose_files: bool
    write_plugins_txt_snippet: bool
    seven_zip_executable: SevenZipPath
    author: str = DEFAULT_AUTHOR
    description: str = DEFAULT_DESCRIPTION
    main_label: str = DEFAULT_MAIN_LABEL
    packages_directory_name: str = DEFAULT_PACKAGES_DIRECTORY_NAME
    plugins_txt_snippet_name: str = DEFAULT_PLUGINS_TXT_SNIPPET_NAME


@dataclass(frozen=True, slots=True)
class GenerationReport:
    """Summarise the generated output.

    ✨ PURE DATA ✨

    Attributes:
        generated_pairs: Number of plugin/archive pairs written.
        created_packages: Number of ``.7z`` packages created.
        output_directory: Directory containing the loose output.
        packages_directory: Directory containing the 7z packages, if any.
        plugins_txt_snippet_path: Snippet path, if one was written.
    """

    generated_pairs: int
    created_packages: int
    output_directory: Path
    packages_directory: Path | None
    plugins_txt_snippet_path: Path | None


def build_empty_starfield_small_master(
    author: str = DEFAULT_AUTHOR,
    description: str = DEFAULT_DESCRIPTION,
    main_label: str = DEFAULT_MAIN_LABEL,
) -> bytes:
    """Build a minimal Starfield small-master plugin.

    ✨ PURE FUNCTION ✨

    The output is a single ``TES4`` record with:

    - the Starfield master flag
    - the Starfield small/light flag (`0x100`)
    - ``HEDR`` set to plugin version ``0.96``
    - ``CNAM``, ``SNAM``, and ``BNAM`` metadata subrecords

    Args:
        author: Author string written to ``CNAM``.
        description: Description string written to ``SNAM``.
        main_label: Group label written to ``BNAM``. ``"Main"`` matches the
            conventional archive suffix ``- Main.ba2``.

    Returns:
        Encoded Starfield plugin bytes.
    """
    payload = _build_tes4_payload(author=author, description=description, main_label=main_label)
    record_flags = TES4_FLAG_MASTER | TES4_FLAG_SMALL_MASTER
    return _build_starfield_record(
        signature=b"TES4",
        payload=payload,
        flags=record_flags,
        form_id=0,
    )



def build_empty_starfield_general_ba2() -> bytes:
    """Build an empty Starfield general BA2 archive.

    ✨ PURE FUNCTION ✨

    Community reverse engineering indicates that Starfield general BA2 archives
    use version ``2`` and expand the old Fallout 4-style header by eight bytes.
    For an empty archive there are no file records and no names table, so the
    names offset points to the end of the fixed 32-byte header.

    Returns:
        Encoded BA2 bytes for an empty general archive.
    """
    header_size = struct.calcsize("<4sI4sIQII")
    return struct.pack(
        "<4sI4sIQII",
        b"BTDX",
        STARFIELD_BA2_GENERAL_VERSION,
        STARFIELD_BA2_GENERAL_TYPE,
        0,
        header_size,
        STARFIELD_BA2_HEADER_UNKNOWN_0,
        STARFIELD_BA2_HEADER_UNKNOWN_1,
    )



def generate_pairs(config: GenerationConfig) -> GenerationReport:
    """Generate the requested stub pairs and optional 7z packages.

    ⚠️ IMPURE FUNCTION ⚠️

    Side effects:
        - Creates directories
        - Writes plugin and BA2 files
        - Optionally invokes 7-Zip and writes ``.7z`` packages
        - Optionally writes a ``plugins.txt`` snippet

    Args:
        config: Immutable generation settings.

    Returns:
        Summary report describing the emitted files.

    Raises:
        FileNotFoundError: If 7-Zip packaging was requested but no executable was found.
        subprocess.CalledProcessError: If a 7-Zip invocation fails.
        ValueError: If the configuration is invalid.
    """
    _validate_config(config)

    specs = build_pair_specs(config)
    plugin_bytes = build_empty_starfield_small_master(
        author=config.author,
        description=config.description,
        main_label=config.main_label,
    )
    archive_bytes = build_empty_starfield_general_ba2()

    config.output_directory.mkdir(parents=True, exist_ok=True)
    packages_directory = (
        config.output_directory / config.packages_directory_name if config.create_packages else None
    )
    if packages_directory is not None:
        packages_directory.mkdir(parents=True, exist_ok=True)

    for spec in specs:
        _write_binary_file(config.output_directory / spec.plugin_filename, plugin_bytes)
        _write_binary_file(config.output_directory / spec.archive_filename, archive_bytes)

    created_packages = _create_packages_if_requested(
        config=config,
        specs=specs,
        packages_directory=packages_directory,
    )

    if config.create_packages and not config.keep_loose_files:
        _delete_loose_files(config.output_directory, specs)

    plugins_txt_snippet_path = _write_plugins_txt_snippet_if_requested(config, specs)

    return GenerationReport(
        generated_pairs=len(specs),
        created_packages=created_packages,
        output_directory=config.output_directory,
        packages_directory=packages_directory,
        plugins_txt_snippet_path=plugins_txt_snippet_path,
    )



def build_pair_specs(config: GenerationConfig) -> tuple[PairSpec, ...]:
    """Create immutable file specifications for each requested pair.

    ✨ PURE FUNCTION ✨

    Args:
        config: Immutable generation settings.

    Returns:
        Tuple of per-pair file specifications.
    """
    return tuple(
        _build_pair_spec(
            prefix=config.prefix,
            digits=config.digits,
            index=raw_index,
        )
        for raw_index in range(config.start_index, config.start_index + config.count)
    )



def parse_arguments(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse command-line arguments.

    ⚠️ IMPURE FUNCTION ⚠️

    Args:
        argv: Optional argument sequence. ``None`` means use ``sys.argv``.

    Returns:
        Parsed namespace.
    """
    parser = argparse.ArgumentParser(
        description=(
            "Generate 256 empty Starfield small-master / BA2 pairs and optionally package "
            "each pair into its own .7z archive."
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("output_directory", type=Path, help="Directory to write generated files into.")
    parser.add_argument("--prefix", default=DEFAULT_PREFIX, help="Prefix used for generated file stems.")
    parser.add_argument("--count", type=int, default=DEFAULT_COUNT, help="Number of stub pairs to generate.")
    parser.add_argument("--start-index", type=int, default=0, help="First numeric suffix to generate.")
    parser.add_argument(
        "--digits",
        type=int,
        default=None,
        help="Zero-padding width for numeric suffixes. Defaults to the width needed for the requested range.",
    )
    parser.add_argument(
        "--skip-packaging",
        action="store_true",
        help="Generate loose files only and do not invoke 7-Zip.",
    )
    parser.add_argument(
        "--delete-loose-after-packaging",
        action="store_true",
        help="Delete the loose .esm and .ba2 files after successful 7-Zip packaging.",
    )
    parser.add_argument(
        "--seven-zip",
        default=None,
        help="Explicit path or command name for the 7-Zip executable.",
    )
    parser.add_argument(
        "--write-plugins-txt-snippet",
        action="store_true",
        help="Also emit a plugins.txt snippet with all generated .esm entries enabled.",
    )
    parser.add_argument("--author", default=DEFAULT_AUTHOR, help="CNAM / author value.")
    parser.add_argument("--description", default=DEFAULT_DESCRIPTION, help="SNAM / description value.")
    parser.add_argument("--main-label", default=DEFAULT_MAIN_LABEL, help="BNAM value, usually 'Main'.")
    parser.add_argument(
        "--packages-directory-name",
        default=DEFAULT_PACKAGES_DIRECTORY_NAME,
        help="Subdirectory name used for .7z output when packaging is enabled.",
    )
    parser.add_argument(
        "--plugins-txt-snippet-name",
        default=DEFAULT_PLUGINS_TXT_SNIPPET_NAME,
        help="Filename used when writing the plugins.txt snippet.",
    )
    return parser.parse_args(argv)



def build_config_from_arguments(arguments: argparse.Namespace) -> GenerationConfig:
    """Convert parsed arguments into an immutable configuration.

    ✨ PURE FUNCTION ✨

    Args:
        arguments: Parsed argument namespace.

    Returns:
        Immutable generation configuration.
    """
    resolved_digits = derive_digits(
        digits=arguments.digits,
        start_index=arguments.start_index,
        count=arguments.count,
    )
    create_packages = not arguments.skip_packaging
    seven_zip_executable = resolve_seven_zip_executable(arguments.seven_zip, create_packages)
    return GenerationConfig(
        output_directory=arguments.output_directory,
        prefix=arguments.prefix,
        count=arguments.count,
        start_index=arguments.start_index,
        digits=resolved_digits,
        create_packages=create_packages,
        keep_loose_files=not arguments.delete_loose_after_packaging,
        write_plugins_txt_snippet=arguments.write_plugins_txt_snippet,
        seven_zip_executable=seven_zip_executable,
        author=arguments.author,
        description=arguments.description,
        main_label=arguments.main_label,
        packages_directory_name=arguments.packages_directory_name,
        plugins_txt_snippet_name=arguments.plugins_txt_snippet_name,
    )



def derive_digits(digits: int | None, start_index: int, count: int) -> int:
    """Derive a zero-padding width.

    ✨ PURE FUNCTION ✨

    Args:
        digits: Explicit width if provided.
        start_index: First numeric suffix.
        count: Number of values to generate.

    Returns:
        Padding width for formatted numeric suffixes.
    """
    match digits:
        case int() as explicit_digits:
            return explicit_digits
        case None:
            highest_index = max(start_index + count - 1, 0)
            return max(3, len(str(highest_index)))



def resolve_seven_zip_executable(preferred: str | None, packaging_enabled: bool) -> SevenZipPath:
    """Resolve the 7-Zip executable path.

    ⚠️ IMPURE FUNCTION ⚠️

    Args:
        preferred: Explicit executable path or command name.
        packaging_enabled: Whether packaging is enabled.

    Returns:
        Resolved executable string or ``None`` when packaging is disabled.

    Raises:
        FileNotFoundError: If an explicit or implicit 7-Zip executable cannot be found.
    """
    match packaging_enabled, preferred:
        case (False, _):
            return None
        case (True, str() as preferred_value):
            return _resolve_explicit_seven_zip(preferred_value)
        case (True, None):
            return _resolve_implicit_seven_zip()



def main(argv: Sequence[str] | None = None) -> int:
    """Run the command-line entry point.

    ⚠️ IMPURE FUNCTION ⚠️

    Args:
        argv: Optional argument sequence. ``None`` means use ``sys.argv``.

    Returns:
        Process exit code.
    """
    arguments = parse_arguments(argv)
    config = build_config_from_arguments(arguments)
    report = generate_pairs(config)
    print(format_report(report))
    return 0



def format_report(report: GenerationReport) -> str:
    """Render a human-readable report.

    ✨ PURE FUNCTION ✨

    Args:
        report: Summary report.

    Returns:
        Multi-line text report.
    """
    lines = [
        f"Generated pairs: {report.generated_pairs}",
        f"Created .7z packages: {report.created_packages}",
        f"Loose output directory: {report.output_directory}",
    ]
    if report.packages_directory is not None:
        lines.append(f"Packages directory: {report.packages_directory}")
    if report.plugins_txt_snippet_path is not None:
        lines.append(f"plugins.txt snippet: {report.plugins_txt_snippet_path}")
    return "\n".join(lines)



def _build_pair_spec(prefix: str, digits: int, index: int) -> PairSpec:
    """Build one immutable pair specification.

    ✨ PURE FUNCTION ✨
    """
    base_name = f"{prefix}{index:0{digits}d}"
    return PairSpec(
        base_name=base_name,
        plugin_filename=f"{base_name}.esm",
        archive_filename=f"{base_name} - Main.ba2",
        package_filename=f"{base_name}.7z",
    )



def _build_tes4_payload(author: str, description: str, main_label: str) -> bytes:
    """Build the payload of the Starfield TES4 record.

    ✨ PURE FUNCTION ✨
    """
    hedR_data = struct.pack(
        "<fII",
        STARFIELD_PLUGIN_VERSION,
        0,
        STARFIELD_NEXT_OBJECT_ID,
    )
    subrecords = (
        _build_subrecord(b"HEDR", hedR_data),
        _build_subrecord(b"CNAM", _build_c_string(author)),
        _build_subrecord(b"SNAM", _build_c_string(description)),
        _build_subrecord(b"BNAM", _build_c_string(main_label)),
    )
    return b"".join(subrecords)



def _build_starfield_record(signature: bytes, payload: bytes, flags: int, form_id: int) -> bytes:
    """Build a Starfield 24-byte record header followed by payload bytes.

    ✨ PURE FUNCTION ✨
    """
    header = struct.pack(
        "<4sIIIIHH",
        signature,
        len(payload),
        flags,
        form_id,
        0,
        STARFIELD_RECORD_VERSION,
        0,
    )
    return header + payload



def _build_subrecord(signature: bytes, payload: bytes) -> bytes:
    """Build a standard subrecord.

    ✨ PURE FUNCTION ✨
    """
    return struct.pack("<4sH", signature, len(payload)) + payload



def _build_c_string(value: str) -> bytes:
    """Encode a null-terminated UTF-8 string.

    ✨ PURE FUNCTION ✨
    """
    return value.encode("utf-8") + b"\x00"



def _write_binary_file(path: Path, data: bytes) -> None:
    """Write bytes to disk.

    ⚠️ IMPURE FUNCTION ⚠️
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)



def _validate_config(config: GenerationConfig) -> None:
    """Validate generation settings.

    ✨ PURE FUNCTION ✨

    Raises:
        ValueError: If the configuration is invalid.
    """
    if config.count < 0:
        raise ValueError("count must be non-negative")
    if config.start_index < 0:
        raise ValueError("start_index must be non-negative")
    if config.digits < 1:
        raise ValueError("digits must be at least 1")
    if not config.prefix:
        raise ValueError("prefix must not be empty")
    if config.create_packages and config.seven_zip_executable is None:
        raise FileNotFoundError(
            "7-Zip packaging was requested, but no 7z/7za/7zr executable could be found"
        )



def _create_packages_if_requested(
    config: GenerationConfig,
    specs: Sequence[PairSpec],
    packages_directory: Path | None,
) -> int:
    """Create per-pair 7z packages when requested.

    ⚠️ IMPURE FUNCTION ⚠️
    """
    match config.create_packages, config.seven_zip_executable, packages_directory:
        case (False, _, _):
            return 0
        case (True, None, _):
            raise FileNotFoundError("No 7-Zip executable was resolved")
        case (True, str() as seven_zip, Path() as package_directory):
            for spec in specs:
                _package_single_pair(
                    seven_zip_executable=seven_zip,
                    loose_directory=config.output_directory,
                    packages_directory=package_directory,
                    spec=spec,
                )
            return len(specs)
        case _:
            raise RuntimeError("packaging requested without a packages directory")



def _package_single_pair(
    seven_zip_executable: str,
    loose_directory: Path,
    packages_directory: Path,
    spec: PairSpec,
) -> None:
    """Package one plugin/archive pair into a .7z file.

    ⚠️ IMPURE FUNCTION ⚠️
    """
    package_path = packages_directory / spec.package_filename
    if package_path.exists():
        package_path.unlink()

    command = [
        seven_zip_executable,
        "a",
        "-t7z",
        "-mx=9",
        "-y",
        str(package_path),
        str(loose_directory / spec.plugin_filename),
        str(loose_directory / spec.archive_filename),
    ]
    subprocess.run(command, check=True)



def _delete_loose_files(loose_directory: Path, specs: Iterable[PairSpec]) -> None:
    """Delete loose plugin and BA2 files after packaging.

    ⚠️ IMPURE FUNCTION ⚠️
    """
    for spec in specs:
        for filename in (spec.plugin_filename, spec.archive_filename):
            path = loose_directory / filename
            if path.exists():
                path.unlink()



def _write_plugins_txt_snippet_if_requested(
    config: GenerationConfig,
    specs: Sequence[PairSpec],
) -> Path | None:
    """Write an enabled ``plugins.txt`` snippet when requested.

    ⚠️ IMPURE FUNCTION ⚠️
    """
    if not config.write_plugins_txt_snippet:
        return None

    snippet_path = config.output_directory / config.plugins_txt_snippet_name
    snippet_path.write_text(render_plugins_txt_snippet(specs), encoding="utf-8")
    return snippet_path



def render_plugins_txt_snippet(specs: Sequence[PairSpec]) -> str:
    """Render Starfield ``plugins.txt`` lines for the generated masters.

    ✨ PURE FUNCTION ✨

    Args:
        specs: Generated pair specifications.

    Returns:
        ``plugins.txt`` content with each generated plugin enabled.
    """
    return "\n".join(f"*{spec.plugin_filename}" for spec in specs) + "\n"



def _resolve_explicit_seven_zip(preferred: str) -> str:
    """Resolve an explicitly requested 7-Zip executable.

    ⚠️ IMPURE FUNCTION ⚠️
    """
    preferred_path = Path(preferred)
    if preferred_path.is_file():
        return str(preferred_path)

    resolved = shutil.which(preferred)
    if resolved is None:
        raise FileNotFoundError(f"Could not find the requested 7-Zip executable: {preferred}")
    return resolved



def _resolve_implicit_seven_zip() -> str:
    """Resolve a 7-Zip executable from common command names.

    ⚠️ IMPURE FUNCTION ⚠️

    Raises:
        FileNotFoundError: If no supported 7-Zip command was found.
    """
    for candidate in ("7z", "7za", "7zr"):
        resolved = shutil.which(candidate)
        if resolved is not None:
            return resolved
    raise FileNotFoundError("Could not find 7z, 7za, or 7zr on PATH")


if __name__ == "__main__":
    raise SystemExit(main())
