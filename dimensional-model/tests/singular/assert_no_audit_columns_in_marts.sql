-- The marts (dimensions and facts) hold business columns only: load timestamps, source timestamps and other
-- watermark/audit columns belong in staging, intermediate or meta.etl_watermarks.
-- depends_on: {{ ref('fct_sales') }}
select table_name, column_name
from information_schema.columns
where table_schema = '{{ target.schema }}'
  and (table_name like 'dim\_%' escape '\' or table_name like 'fct\_%' escape '\')
  and (column_name like '%updated_at%' or column_name like '%loaded_at%' or column_name like '\_%' escape '\'
       or column_name like '%watermark%' or column_name like '%hash%')
