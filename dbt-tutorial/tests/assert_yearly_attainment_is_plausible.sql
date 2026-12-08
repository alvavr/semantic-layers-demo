-- Singular test: a query that returns the rows that break a rule. The test passes if it returns nothing.
-- Rule: by year and country, net sales should be between 50% and 150% of the budget (closed years only).
select year(month) as year, country_code, sum(net_sales_eur) / sum(budget_net_sales_eur) as attainment
from {{ ref('mart_budget_vs_actual') }}
where year(month) <= 2025
group by all
having not (sum(net_sales_eur) / sum(budget_net_sales_eur) between 0.5 and 1.5)
