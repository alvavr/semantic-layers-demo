-- dim_product with the three kinds of surrogate key side by side:
--   product_id  INTEGER   sequential, assigned by the incremental dimension (Kimball)
--   product_h64 UBIGINT   64-bit hash of the natural key of the version (DuckDB hash())
--   product_md5 VARCHAR   32-char MD5 hex string (dbt_utils.generate_surrogate_key, the usual dbt default)
select
    product_id,
    hash(sku, valid_from)                                          as product_h64,
    {{ dbt_utils.generate_surrogate_key(['sku', 'valid_from']) }}  as product_md5,
    * exclude (product_id)
from {{ ref('dim_product') }}
