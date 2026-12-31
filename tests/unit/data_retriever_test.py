"""Tests for the data extraction, using a fake storage client."""

import types

import pytest

from storage_recommender.constants import AT_REST_COSTS_PER_GB
from storage_recommender.data_retriever import bytes_to_gb
from storage_recommender.data_retriever import DataRetriever
from storage_recommender.data_row import BucketConfigRow
from storage_recommender.data_row import ReplicationsRow

BUCKETS = {
    'us': ('multi-region', 'US', None),
    'nam4': ('dual-region', 'NAM4', None),
    'custom': ('dual-region', 'US', ['US-WEST1', 'US-EAST4']),
    'asia': ('multi-region', 'ASIA', None),
    'asia1': ('dual-region', 'ASIA1', None),
    'india': ('dual-region', 'IN', ['ASIA-SOUTH2', 'ASIA-SOUTH1']),
    'australia': (
        'dual-region', 'AU', ['AUSTRALIA-SOUTHEAST1', 'AUSTRALIA-SOUTHEAST2']
    ),
    'region': ('region', 'ASIA-SOUTHEAST1', None),
    'unknown': ('region', 'MOON-WEST1', None),
}


def series(value, *labels):
    """Build a time series as returned by Cloud Monitoring."""
    return {
        'labelValues': [{'stringValue': label} for label in labels],
        'pointData': [{'values': [{'int64Value': str(value)}]}]
    }


class FakeStorage:
    """Answer each Monitoring query with the content set for its metric."""

    def __init__(self, metrics=None):
        """Set the response content of each metric."""
        self.metrics = metrics or {}
        self.session = self
        self.token = types.SimpleNamespace(get=self.get_token)

    async def get_token(self):
        """Return a fake access token."""
        return 'token'

    async def post(self, _url, data, **_kwargs):
        """Return the content of the metric named in the query."""
        for metric, content in self.metrics.items():
            if metric in data:
                async def json(content=content, **_kwargs):
                    return content
                return types.SimpleNamespace(json=json)
        raise AssertionError(f'unexpected query {data}')

    async def list_buckets(self, _project):
        """Return a single bucket."""
        return [types.SimpleNamespace(name='us')]

    async def get_bucket_metadata(self, name):
        """Return the metadata of a bucket in BUCKETS."""
        location_type, location, regions = BUCKETS[name]
        metadata = {
            'storageClass': 'STANDARD', 'locationType': location_type,
            'location': location
        }
        if regions:
            metadata['customPlacementConfig'] = {'dataLocations': regions}
        return metadata


@pytest.fixture
def configs():
    """Return the STANDARD price of every location."""
    return [
        BucketConfigRow(
            config_id=index, location=location, storage_class='STANDARD',
            dual_region=0, multi_region=0, price_at_rest=costs[0],
            price_class_a=0, price_class_b=0
        )
        for index, (location, costs) in enumerate(AT_REST_COSTS_PER_GB.items())
    ]


@pytest.fixture
def metrics():
    """Return valid content for every metric."""
    return {
        'total_bytes': {'timeSeriesData': [series(2**31, 'us')]},
        'object_count': {'timeSeriesData': [series(10, 'us')]},
        'object_replications_last_30d': {
            'timeSeriesData': [series(5, 'DEFAULT', 'us')]
        },
        'request_count': {
            'timeSeriesData': [series(7, 'ReadObject', 'us')]
        },
    }


@pytest.mark.parametrize('size,expected', [
    (0, 0), (1, 1), (2**30, 1), (2**30 + 1, 2), (100 * 2**30, 100),
])
def test_bytes_to_gb(size, expected):
    """Sizes are rounded up to the next gibibyte."""
    assert bytes_to_gb(size) == expected


@pytest.mark.asyncio
async def test_buckets_are_matched_to_their_price(configs):
    """Known locations get a price and unknown ones are dropped."""
    retriever = DataRetriever('project', FakeStorage())
    await retriever.build_bucket_data(
        [types.SimpleNamespace(name=name) for name in BUCKETS],
        configs, {}, {}
    )

    prices = {
        row.bucket_name: configs[row.config_id].price_at_rest
        for row in retriever.buckets
    }
    assert prices == {
        'us': 0.026, 'nam4': 0.044, 'custom': 0.0473, 'asia': 0.026,
        'asia1': 0.0506, 'india': 0.0506, 'australia': 0.0506, 'region': 0.02,
    }


@pytest.mark.asyncio
async def test_replication_price_depends_on_location(configs):
    """Asian and Australian buckets have their own rates."""
    retriever = DataRetriever('project', FakeStorage())
    default, turbo = 0.02, 0.04
    rates = {
        'us': default, 'nam4': turbo, 'custom': turbo, 'asia': default,
        'asia1': turbo, 'india': default, 'australia': turbo
    }
    retriever.replications = [
        ReplicationsRow(
            bucket_name=name, replication_price=rate, obj_replications_30d=1
        )
        for name, rate in rates.items()
    ]
    await retriever.build_bucket_data(
        [types.SimpleNamespace(name=name) for name in rates], configs, {}, {}
    )

    assert {
        row.bucket_name: row.replication_price
        for row in retriever.replications
    } == {
        'us': 0.02, 'nam4': 0.04, 'custom': 0.04, 'asia': 0.08,
        'asia1': 0.11, 'india': 0.08, 'australia': 0.12,
    }


@pytest.mark.asyncio
async def test_unknown_methods_are_not_counted():
    """Unknown methods don't crash or inflate another class."""
    # The unknown method comes both first and after a known one
    storage = FakeStorage({'request_count': {'timeSeriesData': [
        series(1000, 'NewMethod', 'us'),
        series(7, 'ReadObject', 'us'),
        series(1000, 'NewMethod', 'us'),
        series(3, 'WriteObject', 'us'),
        series(2, 'GetObjectMetadata', 'us'),
    ]}})
    counts = await DataRetriever('project', storage).sum_operations(1, {})
    assert counts == {'us': {'a': 3, 'b': 9}}


@pytest.mark.asyncio
async def test_retrieve_data(configs, metrics):
    """Every kind of row is filled from the metrics."""
    retriever = DataRetriever('project', FakeStorage(metrics))
    await retriever.retrieve_data(configs)

    assert retriever.buckets[0].size_GB == 2
    assert retriever.buckets[0].avg_obj_per_GB == 5
    assert retriever.operations[0].class_b_count == 7
    assert retriever.replications[0].obj_replications_30d == 5


@pytest.mark.asyncio
async def test_no_replications_is_valid(configs, metrics):
    """A project may only have single region buckets."""
    metrics['object_replications_last_30d'] = {}
    retriever = DataRetriever('project', FakeStorage(metrics))
    await retriever.retrieve_data(configs)
    assert not retriever.replications


@pytest.mark.asyncio
@pytest.mark.parametrize('metric', [
    'total_bytes', 'object_count', 'request_count'
])
async def test_missing_metric_fails(configs, metrics, metric):
    """An empty metric is an error instead of a zero."""
    metrics[metric] = {}
    with pytest.raises(RuntimeError, match=metric):
        await DataRetriever(
            'project', FakeStorage(metrics)
        ).retrieve_data(configs)


@pytest.mark.asyncio
@pytest.mark.parametrize('metric', [
    'total_bytes', 'object_count', 'request_count',
    'object_replications_last_30d'
])
async def test_partial_data_fails(configs, metrics, metric):
    """Partial errors are not ignored."""
    metrics[metric]['partialErrors'] = [{'message': 'too slow'}]
    with pytest.raises(RuntimeError, match='too slow'):
        await DataRetriever(
            'project', FakeStorage(metrics)
        ).retrieve_data(configs)
