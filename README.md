# Storage Recommender

I found mismatches between my GCS billing and my actual GCS usage. So I created
this repo to understand where the money goes, and if I can save some of it by
changing the location of my buckets and/or their storage class (`STANDARD`,
`NEARLINE`, `COLDLINE` or `ARCHIVE`).

The intention of this project is to have a better understanding on how Google
bills us for using google buckets. Information provided in gcs billing page is
not very accurate and they give us the total cost of a month (or last 30 days).
Additionally, according to
[GCS pricing documentation](https://cloud.google.com/storage/pricing), a
bucket cost is based on three components:

1. Data storage costs,
2. Data processing costs,
3. Network usage costs;

but this document does not explain how much a bucket is spending for each
component.

For this reason, we developed an ETL process in which we Extract all the data
from Google metrics such as `object_count`, `total_bytes`, etc; we
Transform the data to make it usable and understandable, to later, Load it into
BigQuery.
After running this ETL process, we can answer the most common questions about our
bucket costs by performing SQL queries.

## Extraction

In the extraction phase we retrieve data from 4 metrics: `total_bytes`,
`request_count`, `object_count` and `object_replications_last_30d`.
Since we need to have the amount of GB stored in each bucket, we pull the first
one.

The second metric is to calculate the amount of class A and class B operations
performed in each bucket. This metric groups requests by a few categories and
we decide to classify them in class A, B, free or deletions as follows:

- Class A
  - `WriteObject`
  - `ListObjects`
  - `ComposeObject`
  - `RewriteObject.From`
  - `RewriteObject.To`
  - `SetIamPolicy`
  - `CloneObject.To`
  - `CloneObject.From`
  - `UpdateObjectMetadata`
- Class B
  - `ReadObject`
  - `GetBucketMetadata`
  - `GetIamPolicy`
  - `GetObjectMetadata`
  - `TestIamPermissions`
- Deletion class
  - `DeleteObject`
- Free class
  - `DeleteBucket`
  - `CreateBucket`
  - `HttpOptions`
  - `UpdateBucketMetadata`

We will use `object_count` and `object_replications_last_30d` to
calculate an *approximation* of the amount of data replicated in dual or
multi-region buckets.

## Transformation

We did a few transformations to have the data accessible from BigQuery and to
allow better performance at query time. Some of them are really easy such as
transforming bytes into GB (`total_bytes` to `size_GB`), but others are
more complex. For instance, we create `avg_obj_per_GB` = `object_count` /
`size_GB`. This new value is the average of objects per GB in the bucket.
We need this data since Google defined the cost of replications in terms of
*GBs* replicated, but pulled metrics give us the amount of *objects* replicated
(not the amount of GB). Since we perform a calculation with this average,
the replication cost will be an *approximation*.

Google's prices are per gibibyte, so every *GB* in this project is 2^30 bytes.

Buckets in a configurable dual-region are stored with both regions in their
location (for example `dual-region-US-EAST4+US-WEST1`) and their price at
rest is the sum of both regions, since Google bills each of them.

## Load

This phase of the process is quite simple, we load all the data in BQ tables.
We will have these 4 tables:

- `gcs_bucket_config`
  - `config_id`
  - `location`
  - `storage_class`
  - `dual_region`
  - `multi_region`
  - `price_at_rest`
  - `price_class_a`
  - `price_class_b`
- `gcs_buckets`
  - `bucket_name`
  - `location`
  - `default_storage_class`
  - `config_id`
  - `object_count`
  - `size_GB`
  - `avg_obj_per_GB`
- `gcs_operations`
  - `bucket_name`
  - `class_a_count`
  - `class_b_count`
  - `class_f_count`
  - `deletions_count`
- `gcs_replications`
  - `bucket_name`
  - `replication_price`
  - `obj_replications_30d`

## How to run this process

Storage recommender is a cloud-run app. To run the whole process we need to
hit an endpoint with a `curl` command. To do so, we need to set our gcloud
token as follows:

```bash
AUTH_TOKEN=$(gcloud auth print-identity-token --project <project>)
```

And later we can execute the `curl` command:

```bash
curl -X POST -H "Authorization: Bearer ${AUTH_TOKEN}" https://<cloud-run-url>/recommend\?dryrun\=1
```

When passing the parameter `dryrun=1` the process will run but it will not
store data into BQ tables. Please, recall to remove this parameter if you want
to remove old data and store new one at BQ.

Each table is replaced in a single step: if something fails, it keeps its old
data. Tables are replaced one by one, so after an error some of them may already
have new data. Run the process again to update them all.

### Run it locally

Set `GOOGLE_APPLICATION_CREDENTIALS` to the path of a service account key and
`GOOGLE_CLOUD_PROJECT` to your project, and start the app with docker compose:

```bash
export GOOGLE_APPLICATION_CREDENTIALS=/path/to/key.json
export GOOGLE_CLOUD_PROJECT=<project>
docker compose up --build storage_recommender
curl -X POST http://localhost:8080/recommend?dryrun=1
```

Unit tests don't need a key:

```bash
docker compose run --build --rm --no-deps tests tests/unit
```

## How to use this data

Now that we have the data stored in BQ we are able to run queries to answer
the most common questions about our GCS costs.
According to
[GCS pricing documentation](https://cloud.google.com/storage/pricing) the
cost is based in three components:

1. Data Storage Costs
   - Cost at rest
2. Data Processing Costs
   - Operation Charges
   - Inter-region Replication
3. Network Usage

We have three costs associated to components 1 and 2, but we decide to not
calculate any cost for the third component.
This component will bill us for each data read or write between two regions.
This is a type of operation that we rarely perform (or never perform).
If we decide to do reads or writes between regions in the future,
we will need to add network costs calculation to this project.

## SQL Queries to answer common questions

We collect all the data to answer the following questions:

1. List buckets by total cost
2. List buckets by each individual cost (Cost at rest, operations, replication)
3. Sort either of above by highest
4. View the different options for config & their cost
5. Calculate the difference between each option and the current actual cost
6. Sort either of the two above by highest

Questions 1, 2 and 3 can be addressed by the following query:

```sql
SELECT B.bucket_name, BC.location, BC.storage_class,
(BC.price_at_rest * B.size_GB) as cost_at_rest,
(OP.class_a_count / 1000 * BC.price_class_a + OP.class_b_count / 1000 * BC.price_class_b) as operations_costs,
IFNULL(R.obj_replications_30d / B.avg_obj_per_GB * R.replication_price, 0) as replication_costs,
(BC.price_at_rest * B.size_GB) +
(OP.class_a_count / 1000 * BC.price_class_a + OP.class_b_count / 1000 * BC.price_class_b) +
IFNULL(R.obj_replications_30d / B.avg_obj_per_GB * R.replication_price, 0) as total_costs
FROM `<project>.billing.gcs_buckets` as B INNER JOIN
`<project>.billing.gcs_bucket_config` as BC ON B.config_id = BC.config_id INNER JOIN
`<project>.billing.gcs_operations` as OP ON B.bucket_name = OP.bucket_name LEFT JOIN
`<project>.billing.gcs_replications` as R ON B.bucket_name = R.bucket_name
ORDER BY total_costs desc
```

`cost_at_rest` is straightforward: note that the `price_at_rest` depends on
the bucket configuration and therefore, this data is stored in
the `gcs_bucket_config` table.

Operation cost is the sum of cost of class A operation + cost of class B
operations.
According to google documentation, `operations_costs` is stated per 1000
operations, thus, we multiply the amount of operations by price and divide it
by 1000.

We have an approximation for replication costs: we divide the amount of object
replications in 30 days by the `avg_obj_per_GB` in this bucket. This will
give us an approximation of the amount of GBs that we are replicating in 30
days. If we multiply this approximation to the `replication_price` we will
have the `replication_costs`.

Finally the last column is the sum of these three columns which entails the
`total_costs`.

Note that we do a `LEFT JOIN` when joining the `gcs_replications` table
because we only have records for buckets that are dual or multi-region.
We expect having a NULL for single region buckets and we have to use the IFNULL
function to cast a 0.

Questions 4, 5 and 6 can be addressed by the following query:

```sql
SELECT B.bucket_name, BC.location as given_location, BC.storage_class as
given_SC, B.default_storage_class as actual_SC, B.location as actual_location,
(BC.price_at_rest * B.size_GB) as cost_at_rest,
(OP.class_a_count / 1000 * BC.price_class_a + OP.class_b_count / 1000 * BC.price_class_b) as operations_costs,
IFNULL(R.obj_replications_30d / B.avg_obj_per_GB * R.replication_price * (BC.multi_region + BC.dual_region), 0) as replication_costs,
(BC.price_at_rest * B.size_GB) +
(OP.class_a_count / 1000 * BC.price_class_a + OP.class_b_count / 1000 * BC.price_class_b) +
IFNULL(R.obj_replications_30d / B.avg_obj_per_GB * R.replication_price * (BC.multi_region + BC.dual_region), 0) as total_costs
FROM `<project>.billing.gcs_buckets` as B,
`<project>.billing.gcs_bucket_config` as BC INNER JOIN
`<project>.billing.gcs_operations` as OP ON B.bucket_name = OP.bucket_name LEFT JOIN
`<project>.billing.gcs_replications` as R ON B.bucket_name = R.bucket_name
WHERE B.bucket_name = <bucket_to_analyse>
ORDER BY total_costs
```

This query is similar to the previous one but it shows three differences:

- We add a WHERE clause to choose the bucket to analyse.
- We replace the first INNER JOIN with an all-vs-all join. We will see the actual
  location/storage_class and all possible configurations with their costs.
- We add for `replication_costs` a multiplier by (`multi_region` +
  `dual_region`). This sum will be 0 if bucket config is single region, and
  therefore, the `replication_costs` is 0 which is desired. When multi or dual
  region this sum will be 1 and we will end up calculating `replication_costs`
  as it was in previous query.

## About this project

This is my own work, and I share it here as part of my portfolio. If you want to
use it, please ask me first.

Leandro Nahabedian
