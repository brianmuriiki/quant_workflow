
"""Read-only universe compatibility probe."""

from brain_research.authentication import (
    authenticate,
    get_base_url,
)

UNIVERSES = [
    "TOP3000",
    "TOP2500",
    "TOP2000U",
    "TOP2000",
    "TOP1000",
    "TOP500",
    "MINVOL1M",
    "MINVOL10M",
]

REGIONS = ["CHN", "ASI"]


def main():
    session = authenticate()
    base_url = get_base_url()

    print("\n=== UNIVERSE COMPATIBILITY PROBE ===")

    for region in REGIONS:
        print(f"\nRegion: {region}")

        for universe in UNIVERSES:
            params = {
                "instrumentType": "EQUITY",
                "region": region,
                "delay": 1,
                "universe": universe,
                "limit": 1,
                "offset": 0,
            }

            try:
                response = session.get(
                    f"{base_url}/data-sets",
                    params=params,
                    timeout=(10, 30),
                )

                if response.status_code != 200:
                    print(
                        f"{universe}: HTTP "
                        f"{response.status_code}"
                    )
                    continue

                data = response.json()

                print(
                    f"{universe}: "
                    f"count={data.get('count', 'unknown')}"
                )

            except Exception as exc:
                print(
                    f"{universe}: ERROR "
                    f"{type(exc).__name__}"
                )

    print("\nRead-only probe complete.")
    print("Simulation submission: DISABLED")


if __name__ == "__main__":
    main()
