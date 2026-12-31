"""Models of the rows stored in BigQuery."""

from pydantic import BaseModel
from pydantic import NonNegativeFloat
from pydantic import NonNegativeInt


class BucketConfigRow(BaseModel):
    """Prices of a location and storage class (gcs_bucket_config table)."""

    config_id: NonNegativeInt
    location: str
    storage_class: str
    dual_region: NonNegativeInt
    multi_region: NonNegativeInt
    price_at_rest: NonNegativeFloat
    price_class_a: NonNegativeFloat
    price_class_b: NonNegativeFloat


class BucketsRow(BaseModel):
    """Size and configuration of a bucket (gcs_buckets table)."""

    bucket_name: str
    location: str
    default_storage_class: str
    config_id: NonNegativeInt
    object_count: NonNegativeInt
    size_GB: NonNegativeInt
    avg_obj_per_GB: NonNegativeFloat


class OperationsRow(BaseModel):
    """Operations of a bucket by class (gcs_operations table)."""

    bucket_name: str
    class_a_count: NonNegativeInt
    class_b_count: NonNegativeInt
    class_f_count: NonNegativeInt
    deletions_count: NonNegativeInt


class ReplicationsRow(BaseModel):
    """Replicated objects of a bucket (gcs_replications table)."""

    bucket_name: str
    replication_price: NonNegativeFloat
    obj_replications_30d: NonNegativeInt
