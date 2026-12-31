"""Extract bucket data from GCS and Cloud Monitoring."""

import asyncio
import logging
from typing import Any

from gcloud.aio.storage import Bucket
from gcloud.aio.storage import Storage

from .constants import DEFAULT_REPLICATION_COST
from .constants import dual_region_location
from .constants import GCP_MONITORING_BASE_URL
from .constants import REPLICATION_COSTS_BY_LOCATION
from .constants import STORAGE_URL
from .constants import TURBO_REPLICATION_COST
from .data_row import BucketConfigRow
from .data_row import BucketsRow
from .data_row import OperationsRow
from .data_row import ReplicationsRow
from .time_series import TimeSeriesData

logger = logging.getLogger(__name__)


def bytes_to_gb(size_bytes: float) -> int:
    """Convert bytes to billable GB (2^30 bytes), rounding up."""
    # Google pricing document says how much it cost per GB (but not MBs).
    # Since we don't know how much it cost a bunch of MBs, we assume worst case
    # rounding ceiling (ex 2.45 GB -> 3 GB)
    # Prices are per gibibyte (2^30 bytes), even when Google says "GB".
    return int(-(-size_bytes // 2**30))


def check_response(content: dict[str, Any]) -> None:
    """Raise RuntimeError if a Cloud Monitoring response is incomplete."""
    # HTTP errors are already raised by the session, but a query can also
    # succeed with incomplete data.
    if content.get('partialErrors'):
        raise RuntimeError('Incomplete data from Cloud Monitoring: '
                           f'{content["partialErrors"]}')


class DataRetriever:
    """Collect the rows to be stored in BigQuery for a project.

    After calling retrieve_data, the rows are available as dictionaries in
    buckets, operations and replications.
    """

    method_to_class = {'WriteObject': 'a', 'ListObjects': 'a',
                       'ComposeObject': 'a', 'RewriteObject.From': 'a',
                       'RewriteObject.To': 'a', 'SetIamPolicy': 'a',
                       'CloneObject.To': 'a', 'CloneObject.From': 'a',
                       'UpdateObjectMetadata': 'a',
                       'ReadObject': 'b', 'GetBucketMetadata': 'b',
                       'GetIamPolicy': 'b', 'GetObjectMetadata': 'b',
                       'TestIamPermissions': 'b',
                       'DeleteObject': 'd',
                       'DeleteBucket': 'f', 'CreateBucket': 'f',
                       'HttpOptions': 'f', 'UpdateBucketMetadata': 'f'}

    def __init__(self, project: str, storage: Storage) -> None:
        """Prepare an empty retriever for the given project."""
        self.buckets: list[BucketsRow] = []
        self.operations: list[OperationsRow] = []
        self.replications: list[ReplicationsRow] = []
        self.project = project
        self.storage = storage
        self.url = (f'{GCP_MONITORING_BASE_URL}'
                    f'/v3/projects/{self.project}/timeSeries:query')

    async def retrieve_data(self, configs: list[BucketConfigRow]) -> None:
        """Fill the attributes with data.

        Buckets and their metadata come from the gcloud.aio.storage library.
        Total bytes, object count, replications and operations come from
        Google metrics.

        Raises RuntimeError if the metrics are missing or incomplete.
        """
        headers = {
            'Metadata-Flavor': 'Google',
            'Authorization': f'Bearer {await self.storage.token.get()}',
        }

        results = await asyncio.gather(
            self.get_total_bytes(minutes=15, headers=headers),
            self.get_object_count(minutes=15, headers=headers),
            self.storage.list_buckets(self.project),  # type: ignore
            self.sum_replications(minutes=90, headers=headers),
            self.sum_operations(minutes=43800,  # 30 days
                                headers=headers),
        )
        bucket_bytes, bucket_objects, buckets, _, sum_operations = results

        # Any project with buckets has these metrics. Fail instead of letting
        # the caller replace good data with zeros.
        for name, data in (('total_bytes', bucket_bytes),
                           ('object_count', bucket_objects),
                           ('request_count', sum_operations)):
            if not data:
                raise RuntimeError(f'Cloud Monitoring returned no {name} data')

        self.build_operations(sum_operations)
        await self.build_bucket_data(buckets, configs,
                                     bucket_bytes, bucket_objects)

    async def build_bucket_data(self, buckets: list[Bucket],
                                configs: list[BucketConfigRow],
                                bucket_bytes: dict[str, int],
                                bucket_objects: dict[str, int],
                                ) -> None:
        """Fill self.buckets by merging bucket metadata with Google metrics.

        Buckets without a matching config are dropped. Replication prices are
        also adjusted to the location of each bucket. The main fields are:

        - location = <locationType>-US-CENTRAL1 | <locationType>-US-EAST1 | ...
             | <locationType>-US (for multi region)
             | <locationType>-NAM4 (for predefined dual region)
             | <locationType>-US-EAST4+US-WEST1 (for configurable dual region)
        - locationType = region | dual-region | multi-region
        - default_storage_class = STANDARD | NEARLINE | COLDLINE | ARCHIVE
        """
        replication_costs: dict[str, dict[float, float]] = {}
        for bucket in buckets:
            metadata = await self.storage.get_bucket_metadata(bucket.name)
            storage_class = metadata['storageClass']
            location = f'{metadata["locationType"]}-{metadata["location"]}'
            # Configurable dual-regions only have a generic location (ex US)
            regions = metadata.get('customPlacementConfig',
                                   {}).get('dataLocations')
            if regions:
                location = dual_region_location(regions)
            for prefix, costs in REPLICATION_COSTS_BY_LOCATION.items():
                if location.startswith(prefix):
                    replication_costs[bucket.name] = costs
            obj_count = int(bucket_objects.get(bucket.name, 0))
            size = bucket_bytes.get(bucket.name, 0)
            obj_per_gb = 1. if size == 0 else obj_count / size

            config_id = None
            for bucket_conf in configs:
                if (bucket_conf.location == location
                        and bucket_conf.storage_class == storage_class):
                    config_id = bucket_conf.config_id
                    break
            if config_id is None:  # Dropping buckets with no config
                logger.info('Bucket %s does not have bucket config',
                            bucket.name)
                continue
            self.buckets.append(BucketsRow(
                bucket_name=bucket.name, location=location,
                default_storage_class=storage_class, config_id=config_id,
                object_count=obj_count, size_GB=size,
                avg_obj_per_GB=obj_per_gb,
            ).model_dump())

        # Replication metrics don't include the location, so local rates are
        # applied here, once each bucket's location is known.
        for row in self.replications:
            price = row['replication_price']
            costs = replication_costs.get(row['bucket_name'], {})
            row['replication_price'] = costs.get(price, price)

    async def get_total_bytes(self, minutes: int, headers: dict[str, str],
                              ) -> dict[str, int]:
        """Return the size of each bucket in GB, by bucket name."""
        mql_query = (
            'fetch gcs_bucket::'
            f'{STORAGE_URL}storage/total_bytes '
            f'| group_by {str(minutes)}m, '
            '[value_total_bytes_mean: mean(value.total_bytes)] '
            '| group_by [resource.bucket_name], '
            '[value_total_bytes_mean_max: max(value_total_bytes_mean)] '
            f'| within {str(minutes)}m'
        )
        response = await self.storage.session.post(
            self.url, data=f'{{"query": "{mql_query}" }}', headers=headers,
        )
        content: dict[str, Any] = await response.json(content_type=None)
        check_response(content)

        bucket_bytes: dict[str, int] = {}
        for item in content.get('timeSeriesData', []):
            time_series = TimeSeriesData(item)
            size_gb = bytes_to_gb(time_series.value)
            bucket_bytes[time_series.fst_label()] = size_gb

        return bucket_bytes

    async def get_object_count(self, minutes: int, headers: dict[str, str],
                               ) -> dict[str, int]:
        """Return the number of objects in each bucket, by bucket name."""
        mql_query = (
            'fetch gcs_bucket::'
            f'{STORAGE_URL}storage/object_count '
            f'| group_by {str(minutes)}m, '
            '[value_object_count_mean: mean(value.object_count)] '
            '| group_by [resource.bucket_name], '
            '[value_object_count_mean_max: max(value_object_count_mean)] '
            f'| within {str(minutes)}m'
        )
        response = await self.storage.session.post(
            self.url, data=f'{{"query": "{mql_query}" }}', headers=headers,
        )
        content: dict[str, Any] = await response.json(content_type=None)
        check_response(content)

        bucket_objects: dict[str, int] = {}
        for item in content.get('timeSeriesData', []):
            time_series = TimeSeriesData(item)
            bucket_objects[time_series.fst_label()] = int(time_series.value)

        return bucket_objects

    async def sum_replications(self, minutes: int, headers: dict[str, str],
                               ) -> None:
        """Fill self.replications with the objects replicated in 30 days.

        Prices are the North American and European ones: build_bucket_data
        adjusts them for other locations.
        """
        mql_query = (
            'fetch gcs_bucket::'
            f'{STORAGE_URL}replication/object_replications_last_30d '
            f'| group_by {str(minutes)}m, '
            '[value_object_replications_last_30d_sum: '
            'sum(value.object_replications_last_30d)] '
            '| group_by [metric.rpo, resource.bucket_name], '
            '[value_object_replications_last_30d_sum_aggregate: '
            'aggregate(value_object_replications_last_30d_sum)] '
            f'| within {str(minutes)}m'
        )
        response = await self.storage.session.post(
            self.url, data=f'{{"query": "{mql_query}" }}', headers=headers,
        )
        content: dict[str, Any] = await response.json(content_type=None)
        check_response(content)

        for item in content.get('timeSeriesData', []):
            time_series = TimeSeriesData(item)
            if time_series.fst_label() != 'DEFAULT':
                price = TURBO_REPLICATION_COST
            else:
                price = DEFAULT_REPLICATION_COST
            self.replications.append(ReplicationsRow(
                bucket_name=time_series.snd_label(), replication_price=price,
                obj_replications_30d=time_series.value,
            ).model_dump())

    async def sum_operations(self, minutes: int, headers: dict[str, str],
                             ) -> dict[str, dict[str, int]]:
        """Return the number of operations by bucket name and class.

        Classes are a, b, d (deletions) and f (free). Methods that are not in
        method_to_class are logged and ignored.
        """
        mql_query = (
            f'fetch gcs_bucket::{STORAGE_URL}api/request_count '
            '| group_by [metric.method, resource.bucket_name], '
            '[value_request_count_aggregate: aggregate(value.request_count)] '
            f'| group_by {str(minutes)}m, '
            '[value_request_count_aggregate_sum: '
            'sum(value_request_count_aggregate)] '
            f'| within {str(minutes)}m'
        )
        response = await self.storage.session.post(
            self.url, data=f'{{"query": "{mql_query}" }}',
            headers=headers, timeout=100,
        )
        content: dict[str, Any] = await response.json(content_type=None)
        check_response(content)

        op_counts: dict[str, dict[str, int]] = {}
        # Creating a dict[bucket_name, dict[ [a|b|d|f] : amount]]
        for item in content.get('timeSeriesData', []):
            time_serie = TimeSeriesData(item)
            try:
                class_ = self.method_to_class[time_serie.fst_label()]
            except KeyError:
                logger.warning('method %s has no class A, B, F or D',
                               time_serie.fst_label())
                continue
            bucket_name = time_serie.snd_label()
            if bucket_name not in op_counts:
                op_counts[bucket_name] = {class_: time_serie.value}
            else:
                if class_ in op_counts[bucket_name]:
                    op_counts[bucket_name][class_] += time_serie.value
                else:
                    op_counts[bucket_name][class_] = time_serie.value
        return op_counts

    def build_operations(self, op_counts: dict[str, dict[str, int]]) -> None:
        """Fill self.operations, using 0 for the classes without operations."""
        for bucket_name, ops_dict in op_counts.items():
            row = OperationsRow(
                bucket_name=bucket_name, class_a_count=0, class_b_count=0,
                class_f_count=0, deletions_count=0,
            )
            if 'a' in ops_dict:
                row.class_a_count = ops_dict['a']
            if 'b' in ops_dict:
                row.class_b_count = ops_dict['b']
            if 'f' in ops_dict:
                row.class_f_count = ops_dict['f']
            if 'd' in ops_dict:
                row.deletions_count = ops_dict['d']
            self.operations.append(row.model_dump())
