
import os

from dotenv import load_dotenv

from brain_research.authentication import authenticate
from brain_research.metadata import (
    discover_metadata,
    MetadataDiscoveryError,
)

load_dotenv()

if __name__ == "__main__":
    try:
        base_url = os.getenv(
            "BRAIN_BASE_URL",
            "https://api.worldquantbrain.com"
        )

        session = authenticate()

        discover_metadata(session, base_url)

        print("\nMetadata discovery completed.")

    except (MetadataDiscoveryError, Exception) as exc:
        print(f"\nDiscovery failed: {exc}")
        raise SystemExit(1)
