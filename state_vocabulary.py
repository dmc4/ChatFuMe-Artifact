"""Read the user-supplied state labels without inferring protocol semantics."""

from pathlib import Path


def load_states_from_file(filepath, *, min_count=1):
    """Keep label order and case. Ignore blank lines and full-line comments."""
    path = Path(filepath)
    first_line = {}
    with path.open(encoding="utf-8-sig") as source:
        for line_no, line in enumerate(source, 1):
            label = line.strip()
            if not label or label.startswith("#"):
                continue
            if label.strip("\"'“”‘’") != label:
                raise ValueError(f"{path}:{line_no}: unexpected quote in state label {label!r}")
            if label in first_line:
                raise ValueError(
                    f"{path}:{line_no}: duplicate state label {label!r} "
                    f"(first seen on line {first_line[label]})"
                )
            first_line[label] = line_no

    if not first_line:
        raise ValueError(f"{path}: no state labels found")
    if len(first_line) < min_count:
        raise ValueError(f"{path}: selection requires at least {min_count} labels, found {len(first_line)}")
    return list(first_line)
