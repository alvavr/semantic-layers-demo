-- Reconciliation: the fact must contain every distinct source line exactly once (duplicates removed, nothing lost),
-- and the same total amount as the newest version of each source line.
-- Expensive on the full source (a dedup of every line); it can be skipped with --exclude.
with source as (
    select count(*) as n_lines, sum(sales_amount) as amount
    from {{ dedup_latest(ref('stg_sales'), 'sales_line_id') }}
),
fact as (
    select count(*) as n_lines, sum(sales_amount) as amount from {{ ref('fct_sales') }}
)
select * from source, fact
where source.n_lines <> fact.n_lines or source.amount <> fact.amount
