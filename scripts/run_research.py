
"""Central BRAIN research runner."""

import argparse
import os
from pathlib import Path

from dotenv import load_dotenv

from brain_research.authentication import authenticate
from brain_research.metadata import (
    discover_metadata,
    MetadataDiscoveryError,
)


ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(
        description="BRAIN research workflow"
    )

    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Refresh cached metadata from BRAIN",
    )

    args = parser.parse_args()

    load_dotenv(ROOT / ".env")

    base_url = os.getenv(
        "BRAIN_BASE_URL",
        "https://api.worldquantbrain.com"
    )

    print("\n=== BRAIN RESEARCH RUNNER ===\n")

    try:
        # Authenticate once for this entire run.
        session = authenticate()

        print("\nAuthentication ready.")

        # Retrieve only missing metadata unless refresh is requested.
        discover_metadata(
            session=session,
            base_url=base_url,
            force=args.refresh,
        )

        print("\nResearch preparation completed.")
        print("Simulation submission: DISABLED")

    except MetadataDiscoveryError as exc:
        print(f"\nMetadata discovery stopped: {exc}")
        raise SystemExit(1)

    finally:
        if "session" in locals():
            session.close()


if __name__ == "__main__":
    main()
