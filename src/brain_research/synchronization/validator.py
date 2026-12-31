
"""Research profile compatibility validation."""

from brain_research.config import load_config

from .cache import load_json


def validate_profiles():
    config = load_config()
    compatibility = load_json("compatibility")

    if compatibility is None:
        raise RuntimeError(
            "Platform cache missing. Run synchronization first."
        )

    observations = compatibility["regions"]

    errors = []
    warnings = []

    for name, profile in config["profiles"].items():
        region = profile["region"]
        universe = profile["universe"]
        delay = profile["delay"]

        print(f"\nChecking {name}...")

        region_data = observations.get(region)

        if region_data is None:
            errors.append(
                f"{name}: region has no recorded observations."
            )
            continue

        if delay not in [region_data["delay"]]:
            errors.append(
                f"{name}: delay {delay} has not been observed."
            )

        universe_data = region_data["universes"].get(
            universe
        )

        if universe_data is None:
            errors.append(
                f"{name}: {universe} has no successful "
                "dataset observation."
            )
            continue

        if universe_data["dataset_count"] <= 0:
            errors.append(
                f"{name}: no datasets recorded."
            )
            continue

        print("Region:", region)
        print("Universe:", universe)
        print("Delay:", delay)
        print(
            "Observed datasets:",
            universe_data["dataset_count"],
        )
        print("Status: PASSED")

        if not compatibility["complete_catalogue"]:
            warnings.append(
                f"{name}: validation is based on partial "
                "observations, not a complete platform catalogue."
            )

    print("\n=== VALIDATION SUMMARY ===")

    for warning in warnings:
        print("WARNING:", warning)

    for error in errors:
        print("ERROR:", error)

    if errors:
        print("Profile validation: FAILED")
        return False

    print("Profile validation: PASSED")
    return True
