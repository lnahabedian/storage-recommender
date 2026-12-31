"""GCP endpoints, scopes and published GCS prices."""

import itertools
import os

STORAGE_URL = 'storage.googleapis.com/'
SCOPES = [
    'https://www.googleapis.com/auth/monitoring',
    'https://www.googleapis.com/auth/devstorage.read_write',
    'https://www.googleapis.com/auth/bigquery.insertdata',
]
GCP_MONITORING_BASE_URL = os.environ.get(
    'GCP_MONITORING_BASE_URL', 'https://monitoring.googleapis.com'
)
BIGQUERY_BASE_URL = os.environ.get(
    'BIGQUERY_BASE_URL', 'https://bigquery.googleapis.com'
)
DATASET = 'billing'

SINGLE_CLASS_A_COSTS = [0.005, 0.01, 0.02, 0.05]    # per 1000 ops
SINGLE_CLASS_B_COSTS = [0.0004, 0.001, 0.01, 0.05]  # per 1000 ops
OTHERS_CLASS_A_COSTS = [0.01, 0.02, 0.04, 0.1]      # per 1000 ops
OTHERS_CLASS_B_COSTS = SINGLE_CLASS_B_COSTS         # per 1000 ops

STORAGE_CLASSES = ['STANDARD', 'NEARLINE', 'COLDLINE', 'ARCHIVE']
# USD per GB per month, in STORAGE_CLASSES order.
# Source: https://cloud.google.com/storage/pricing (checked 2026-12-30)
AT_REST_COSTS_PER_GB: dict[str, list[float]] = {
    'multi-region-ASIA': [0.026, 0.015, 0.00875, 0.003],
    'multi-region-EU': [0.026, 0.015, 0.007, 0.0024],
    'multi-region-US': [0.026, 0.015, 0.007, 0.0024],

    # Predefined dual-regions. Configurable ones are added below.
    'dual-region-ASIA1': [0.0506, 0.0352, 0.0132, 0.0056],
    'dual-region-EUR4': [0.044, 0.022, 0.0088, 0.0028],
    'dual-region-EUR5': [0.0473, 0.0253, 0.0121, 0.0041],
    'dual-region-EUR7': [0.0506, 0.0286, 0.0143, 0.0055],
    'dual-region-EUR8': [0.0528, 0.0297, 0.0143, 0.0055],
    'dual-region-NAM4': [0.044, 0.022, 0.0088, 0.0028],

    'region-AFRICA-SOUTH1': [0.02, 0.01, 0.004, 0.0012],
    'region-ASIA-EAST1': [0.02, 0.01, 0.005, 0.0015],
    'region-ASIA-EAST2': [0.023, 0.016, 0.007, 0.0025],
    'region-ASIA-NORTHEAST1': [0.023, 0.016, 0.006, 0.0025],
    'region-ASIA-NORTHEAST2': [0.02, 0.016, 0.006, 0.0025],
    'region-ASIA-NORTHEAST3': [0.023, 0.016, 0.006, 0.0025],
    'region-ASIA-SOUTH1': [0.02, 0.016, 0.006, 0.0025],
    'region-ASIA-SOUTH2': [0.023, 0.016, 0.006, 0.0025],
    'region-ASIA-SOUTHEAST1': [0.02, 0.01, 0.005, 0.0015],
    'region-ASIA-SOUTHEAST2': [0.023, 0.016, 0.006, 0.0025],
    'region-ASIA-SOUTHEAST3': [0.021, 0.013, 0.0055, 0.0025],
    'region-ASIA-SOUTHEAST4': [0.021, 0.013, 0.005, 0.0015],
    'region-AUSTRALIA-SOUTHEAST1': [0.023, 0.016, 0.006, 0.0025],
    'region-AUSTRALIA-SOUTHEAST2': [0.023, 0.016, 0.006, 0.0025],
    'region-EUROPE-CENTRAL2': [0.023, 0.013, 0.006, 0.0025],
    'region-EUROPE-NORTH1': [0.02, 0.01, 0.004, 0.0012],
    'region-EUROPE-NORTH2': [0.023, 0.013, 0.006, 0.0025],
    'region-EUROPE-SOUTHWEST1': [0.023, 0.0115, 0.0052, 0.0021],
    'region-EUROPE-WEST1': [0.02, 0.01, 0.004, 0.0012],
    'region-EUROPE-WEST10': [0.025, 0.014, 0.007, 0.0025],
    'region-EUROPE-WEST12': [0.023, 0.013, 0.006, 0.0025],
    'region-EUROPE-WEST2': [0.023, 0.013, 0.007, 0.0025],
    'region-EUROPE-WEST3': [0.023, 0.013, 0.006, 0.0025],
    'region-EUROPE-WEST4': [0.02, 0.01, 0.004, 0.0012],
    'region-EUROPE-WEST6': [0.025, 0.014, 0.007, 0.0025],
    'region-EUROPE-WEST8': [0.023, 0.013, 0.006, 0.0025],
    'region-EUROPE-WEST9': [0.023, 0.013, 0.006, 0.0025],
    'region-ME-CENTRAL1': [0.023, 0.013, 0.006, 0.0025],
    'region-ME-CENTRAL2': [0.03, 0.018, 0.006, 0.0027],
    'region-ME-WEST1': [0.021, 0.0125, 0.004, 0.0012],
    'region-NORTHAMERICA-NORTHEAST1': [0.023, 0.013, 0.007, 0.0025],
    'region-NORTHAMERICA-NORTHEAST2': [0.023, 0.013, 0.007, 0.0025],
    'region-NORTHAMERICA-SOUTH1': [0.026, 0.018, 0.006, 0.0027],
    'region-SOUTHAMERICA-EAST1': [0.035, 0.02, 0.007, 0.003],
    'region-SOUTHAMERICA-WEST1': [0.03, 0.018, 0.006, 0.0027],
    'region-US-CENTRAL1': [0.02, 0.01, 0.004, 0.0012],
    'region-US-EAST1': [0.02, 0.01, 0.004, 0.0012],
    'region-US-EAST4': [0.023, 0.013, 0.006, 0.0025],
    'region-US-EAST5': [0.02, 0.01, 0.004, 0.0012],
    'region-US-EAST7': [0.02, 0.01, 0.004, 0.0012],
    'region-US-SOUTH1': [0.02, 0.01, 0.004, 0.0012],
    'region-US-WEST1': [0.02, 0.01, 0.004, 0.0012],
    'region-US-WEST2': [0.023, 0.016, 0.007, 0.0025],
    'region-US-WEST3': [0.023, 0.016, 0.007, 0.0025],
    'region-US-WEST4': [0.023, 0.013, 0.006, 0.0025],
    'region-US-WEST8': [0.02, 0.01, 0.004, 0.0012],
}

# Configurable dual-regions: price of EACH region. Google bills both of them.
DUAL_REGION_COSTS_PER_GB: dict[str, list[float]] = {
    'ASIA-EAST1': [0.022, 0.011, 0.0055, 0.0017],
    'ASIA-SOUTH1': [0.0253, 0.0176, 0.0066, 0.0028],
    'ASIA-SOUTH2': [0.0253, 0.0176, 0.0066, 0.0028],
    'ASIA-SOUTHEAST1': [0.022, 0.011, 0.0055, 0.0017],
    'AUSTRALIA-SOUTHEAST1': [0.0253, 0.0176, 0.0066, 0.0028],
    'AUSTRALIA-SOUTHEAST2': [0.0253, 0.0176, 0.0066, 0.0028],
    'EUROPE-CENTRAL2': [0.0253, 0.0143, 0.0066, 0.0028],
    'EUROPE-NORTH1': [0.022, 0.011, 0.0044, 0.0014],
    'EUROPE-SOUTHWEST1': [0.0253, 0.0143, 0.0066, 0.0028],
    'EUROPE-WEST1': [0.022, 0.011, 0.0044, 0.0014],
    'EUROPE-WEST10': [0.0275, 0.0154, 0.0077, 0.0028],
    'EUROPE-WEST12': [0.0253, 0.0143, 0.0066, 0.0028],
    'EUROPE-WEST3': [0.0253, 0.0143, 0.0066, 0.0028],
    'EUROPE-WEST4': [0.022, 0.011, 0.0044, 0.0014],
    'EUROPE-WEST8': [0.0253, 0.0143, 0.0066, 0.0028],
    'EUROPE-WEST9': [0.0253, 0.0143, 0.0066, 0.0028],
    'NORTHAMERICA-NORTHEAST1': [0.0253, 0.0143, 0.0077, 0.0028],
    'NORTHAMERICA-NORTHEAST2': [0.0253, 0.0143, 0.0077, 0.0028],
    'US-CENTRAL1': [0.022, 0.011, 0.0044, 0.0014],
    'US-EAST1': [0.022, 0.011, 0.0044, 0.0014],
    'US-EAST4': [0.0253, 0.0143, 0.0066, 0.0028],
    'US-EAST5': [0.022, 0.011, 0.0044, 0.0014],
    'US-SOUTH1': [0.022, 0.011, 0.0044, 0.0014],
    'US-WEST1': [0.022, 0.011, 0.0044, 0.0014],
    'US-WEST2': [0.0253, 0.0176, 0.0077, 0.0028],
    'US-WEST3': [0.0253, 0.0176, 0.0077, 0.0028],
    'US-WEST4': [0.0253, 0.0143, 0.0066, 0.0028],
}

# Regions can only be paired within the same location code.
# Source: https://docs.cloud.google.com/storage/docs/locations
DUAL_REGION_GROUPS: dict[str, list[str]] = {
    'ASIA': [
        'ASIA-EAST1',
        'ASIA-SOUTHEAST1',
    ],
    'AU': [
        'AUSTRALIA-SOUTHEAST1',
        'AUSTRALIA-SOUTHEAST2',
    ],
    'CA': [
        'NORTHAMERICA-NORTHEAST1',
        'NORTHAMERICA-NORTHEAST2',
    ],
    'DE': [
        'EUROPE-WEST10',
        'EUROPE-WEST3',
    ],
    'EU': [
        'EUROPE-CENTRAL2',
        'EUROPE-NORTH1',
        'EUROPE-SOUTHWEST1',
        'EUROPE-WEST1',
        'EUROPE-WEST10',
        'EUROPE-WEST12',
        'EUROPE-WEST3',
        'EUROPE-WEST4',
        'EUROPE-WEST8',
        'EUROPE-WEST9',
    ],
    'IN': [
        'ASIA-SOUTH1',
        'ASIA-SOUTH2',
    ],
    'IT': [
        'EUROPE-WEST12',
        'EUROPE-WEST8',
    ],
    'US': [
        'US-CENTRAL1',
        'US-EAST1',
        'US-EAST4',
        'US-EAST5',
        'US-SOUTH1',
        'US-WEST1',
        'US-WEST2',
        'US-WEST3',
        'US-WEST4',
    ],
}
# Pairs that can't be created as a configurable dual-region: they are either
# predefined (NAM4, EUR4) or belong to a more specific location code (DE, IT).
UNAVAILABLE_DUAL_REGIONS = {
    ('EU', 'EUROPE-NORTH1', 'EUROPE-WEST4'),
    ('EU', 'EUROPE-WEST10', 'EUROPE-WEST3'),
    ('EU', 'EUROPE-WEST12', 'EUROPE-WEST8'),
    ('US', 'US-CENTRAL1', 'US-EAST1'),
}
US_EAST5_PARTNERS = {'US-CENTRAL1', 'US-EAST1'}


def dual_region_location(regions: list[str]) -> str:
    """Return a configurable dual-region's name, whatever the region order."""
    return f'dual-region-{"+".join(sorted(r.upper() for r in regions))}'


def configurable_dual_region_costs() -> dict[str, list[float]]:
    """Return the at-rest costs of every available configurable dual-region.

    Each cost is the sum of both regions, since Google bills each of them.
    """
    result: dict[str, list[float]] = {}
    for code, regions in DUAL_REGION_GROUPS.items():
        for first, second in itertools.combinations(sorted(regions), 2):
            if (code, first, second) in UNAVAILABLE_DUAL_REGIONS:
                continue
            if (
                'US-EAST5' in (first, second)
                and not US_EAST5_PARTNERS & {first, second}
            ):
                continue
            result[dual_region_location([first, second])] = [
                round(a + b, 6) for a, b in zip(
                    DUAL_REGION_COSTS_PER_GB[first],
                    DUAL_REGION_COSTS_PER_GB[second], strict=True
                )
            ]
    return result


AT_REST_COSTS_PER_GB.update(configurable_dual_region_costs())

# USD per GB replicated. Rates for North America and Europe.
DEFAULT_REPLICATION_COST = 0.02
TURBO_REPLICATION_COST = 0.04
# More expensive locations, by prefix: maps the rates above to the local ones.
REPLICATION_COSTS_BY_LOCATION: dict[str, dict[float, float]] = {
    'multi-region-ASIA': {DEFAULT_REPLICATION_COST: 0.08},
    'dual-region-ASIA': {
        DEFAULT_REPLICATION_COST: 0.08, TURBO_REPLICATION_COST: 0.11
    },
    'dual-region-AUSTRALIA': {
        DEFAULT_REPLICATION_COST: 0.08, TURBO_REPLICATION_COST: 0.12
    },
}
