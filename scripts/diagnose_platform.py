"""Read-only BRAIN platform diagnostics."""

from pathlib import Path
from dotenv import load_dotenv

from brain_research.authentication import (
    authenticate,
    get_base_url,
)

load_dotenv(Path(".env"))

def main():
    print("\n=== BRAIN PLATFORM DIAGNOSTICS ===")

    session = authenticate()
    base_url = get_base_url()

    profiles = [
        {"region": "CHN", "universe": "LARGE", "delay": 1},
        {"region": "ASI", "universe": "LARGE", "delay": 1},
    ]

    for profile in profiles:
        params = {
            "instrumentType": "EQUITY",
            "region": profile["region"],
            "delay": profile["delay"],
            "universe": profile["universe"],
            "limit": 1,
            "offset": 0,
        }

        print(f"\nChecking: {profile}")

        try:
            response = session.get(
                f"{base_url}/data-sets",
                params=params,
                timeout=(10, 30),
            )

            print("HTTP status:", response.status_code)

            if response.status_code != 200:
                print("Response:", response.text[:300])
                continue

            data = response.json()

            print("Total datasets:", data.get("count"))
            print("Returned records:", len(data.get("results", [])))

            if data.get("results"):
                print(
                    "Sample dataset:",
                    data["results"][0].get("id"),
                )

        except Exception as exc:
            print("Diagnostic error:", type(exc).__name__)

    print("\nSimulation submission: DISABLED")


if __name__ == "__main__":
    main()
