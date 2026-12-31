
"""Observed BRAIN region/universe compatibility."""

OBSERVATIONS = {
    "CHN": {
        "region": "CHN",
        "delay": 1,
        "instrument_type": "EQUITY",
        "universes": {
            "TOP2000U": {
                "dataset_count": 75,
                "status": "observed_with_results",
            },
        },
    },
    "ASI": {
        "region": "ASI",
        "delay": 1,
        "instrument_type": "EQUITY",
        "universes": {
            "TOP500": {
                "dataset_count": 158,
                "status": "observed_with_results",
            },
            "MINVOL1M": {
                "dataset_count": 158,
                "status": "observed_with_results",
            },
            "MINVOL10M": {
                "dataset_count": 158,
                "status": "observed_with_results",
            },
        },
    },
}

TESTED_ZERO_RESULTS = {
    "CHN": [
        "TOP3000",
        "TOP2500",
        "TOP2000",
        "TOP1000",
        "TOP500",
    ],
    "ASI": [
        "TOP3000",
        "TOP2500",
        "TOP2000U",
        "TOP2000",
        "TOP1000",
    ],
}


def build_compatibility():
    return {
        "schema_version": 1,
        "source": "manual_read_only_api_diagnostics",
        "complete_catalogue": False,
        "regions": OBSERVATIONS,
        "tested_zero_results": TESTED_ZERO_RESULTS,
        "notes": [
            "Counts represent matching datasets, not securities.",
            "Zero results do not prove unsupported configurations.",
            "CHN MINVOL probes encountered HTTP 429.",
            "Only delay 1 has been observed in these tests.",
        ],
    }
