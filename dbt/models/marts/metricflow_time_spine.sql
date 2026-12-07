-- Calendario diario que MetricFlow necesita para los cálculos de tiempo (p. ej. crecimiento interanual)
select cast(range as date) as date_day
from range(date '2020-01-01', date '2028-01-01', interval 1 day)
