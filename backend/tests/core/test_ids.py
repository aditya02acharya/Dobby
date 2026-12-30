import re

from dobby.core.ids import new_id


def test_ids_sort_in_the_order_they_were_made():
    ids = [new_id("job") for _ in range(2000)]
    assert ids == sorted(ids)
    assert len(set(ids)) == len(ids)


def test_ids_are_prefixed_and_safe_in_a_url():
    assert re.fullmatch(r"job_[0-9a-z]{26}", new_id("job"))
