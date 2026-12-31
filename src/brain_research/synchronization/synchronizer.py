
"""Local BRAIN platform synchronization."""

from datetime import datetime, timezone

from .cache import (
    load_json,
    save_json,
    fingerprint,
)

from .compatibility import build_compatibility


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def synchronize():
    compatibility = build_compatibility()

    regions = {
        "CHN": {
            "region": "CHN",
            "observed_delays": [1],
            "observed_universes": ["TOP2000U"],
        },
        "ASI": {
            "region": "ASI",
            "observed_delays": [1],
            "observed_universes": [
                "TOP500",
                "MINVOL1M",
                "MINVOL10M",
            ],
        },
    }

    universes = {
        region: details["observed_universes"]
        for region, details in regions.items()
    }

    delays = {
        region: details["observed_delays"]
        for region, details in regions.items()
    }

    snapshots = {
        "compatibility": compatibility,
        "regions": regions,
        "universes": universes,
        "delays": delays,
    }

    changes = {}

    for name, data in snapshots.items():
        old_data = load_json(name)

        old_hash = (
            fingerprint(old_data)
            if old_data is not None
            else None
        )

        new_hash = fingerprint(data)

        if old_hash == new_hash:
            status = "unchanged"
        elif old_data is None:
            status = "created"
        else:
            status = "updated"

        save_json(name, data)

        changes[name] = {
            "status": status,
            "fingerprint": new_hash,
        }

        print(f"{name}: {status}")

    history = load_json("sync_history") or []

    history.append({
        "timestamp": utc_now(),
        "mode": "local_observation_sync",
        "network_requests": 0,
        "changes": changes,
    })

    save_json("sync_history", history)

    capabilities = {
        "last_sync": utc_now(),
        "network_discovery_enabled": False,
        "simulation_submission_enabled": False,
        "regions": list(regions.keys()),
        "observed_delay": 1,
        "complete_catalogue": False,
    }

    save_json("capabilities", capabilities)

    print("\nPlatform synchronization completed.")
    print("Network requests: 0")
    print("Simulation submission: DISABLED")

    return changes
