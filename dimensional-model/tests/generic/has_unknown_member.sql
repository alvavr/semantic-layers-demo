{#
  Every dimension must contain the "unknown" member (key -1), so that a fact whose natural key doesn't match
  (or arrives before its dimension row) can still be loaded with key -1 instead of being dropped or left null.
  Fails if the member is missing or duplicated.
#}
{% test has_unknown_member(model, key_column, unknown_key=-1) %}
select count(*) as n
from {{ model }}
where {{ key_column }} = {{ unknown_key }}
having count(*) <> 1
{% endtest %}
