"""Tests for the price tables."""

from storage_recommender.constants import AT_REST_COSTS_PER_GB
from storage_recommender.constants import dual_region_location


def test_every_location_has_a_price_per_storage_class():
    """Colder storage classes are never more expensive."""
    for location, costs in AT_REST_COSTS_PER_GB.items():
        assert len(costs) == 4, location
        assert costs == sorted(costs, reverse=True), location


def test_configurable_dual_region_bills_both_regions():
    """The price is the sum of both regions."""
    # Example from https://cloud.google.com/storage/pricing
    costs = AT_REST_COSTS_PER_GB['dual-region-US-CENTRAL1+US-WEST1']
    assert costs[0] == 0.044


def test_only_available_pairs_are_listed():
    """Pairs that can't be created are left out."""
    assert len([loc for loc in AT_REST_COSTS_PER_GB if '+' in loc]) == 77
    for pair in (
        'US-CENTRAL1+US-EAST1', 'US-EAST5+US-WEST1',
        'EUROPE-NORTH1+EUROPE-WEST4'
    ):
        assert f'dual-region-{pair}' not in AT_REST_COSTS_PER_GB
    for pair in ('EUROPE-WEST10+EUROPE-WEST3', 'EUROPE-WEST12+EUROPE-WEST8'):
        assert f'dual-region-{pair}' in AT_REST_COSTS_PER_GB


def test_dual_region_location_ignores_order_and_case():
    """The same pair always gets the same name."""
    assert (
        dual_region_location(['us-west1', 'US-EAST4'])
        == 'dual-region-US-EAST4+US-WEST1'
    )
