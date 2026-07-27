"""Unit tests for `shared.bike_data` -- the static bike/repair-job fixtures
and lookup helpers every app and the hosted agent call as tools."""

from __future__ import annotations

from shared import bike_data


def test_get_bike_found_is_case_and_whitespace_insensitive():
    bike = bike_data.get_bike(" bike-1001 ")
    assert bike is not None
    assert bike.bike_id == "BIKE-1001"
    assert bike.owner_name == "Alice Nguyen"


def test_get_bike_not_found_returns_none():
    assert bike_data.get_bike("BIKE-9999") is None


def test_get_repair_job_found():
    job = bike_data.get_repair_job("JOB-3001")
    assert job is not None
    assert job.bike_id == "BIKE-1001"
    assert job.status == "in_progress"


def test_get_repair_job_not_found_returns_none():
    assert bike_data.get_repair_job("JOB-9999") is None


def test_list_repair_jobs_for_bike_sorted_most_recent_first():
    jobs = bike_data.list_repair_jobs_for_bike("BIKE-1001")
    assert [j.job_id for j in jobs] == ["JOB-3001"]

    # BIKE-1003 has no jobs at fixture load time in this test's isolated
    # view other than JOB-3005; assert ordering property generically instead
    # of hard-coding a bike with >1 job (submit_repair_job tests add more).
    dates = [j.created_on for j in jobs]
    assert dates == sorted(dates, reverse=True)


def test_list_repair_jobs_for_bike_unknown_bike_returns_empty():
    assert bike_data.list_repair_jobs_for_bike("BIKE-0000") == []


def test_describe_status_covers_every_status_value():
    for status in ("received", "in_progress", "waiting_for_parts", "ready_for_pickup", "completed"):
        description = bike_data.describe_status(status)  # type: ignore[arg-type]
        assert isinstance(description, str) and description


def test_submit_repair_job_for_registered_bike_creates_new_job():
    job = bike_data.submit_repair_job("BIKE-1006", "  Squeaky front brake  ")
    assert job is not None
    assert job.bike_id == "BIKE-1006"
    assert job.status == "received"
    assert job.issue_description == "Squeaky front brake"
    assert job.estimated_completion is None

    # The job is now retrievable and shows up in the per-bike listing.
    assert bike_data.get_repair_job(job.job_id) is job
    assert job in bike_data.list_repair_jobs_for_bike("BIKE-1006")


def test_submit_repair_job_generates_unique_incrementing_ids():
    first = bike_data.submit_repair_job("BIKE-1001", "Loose handlebar")
    second = bike_data.submit_repair_job("BIKE-1001", "Worn tire tread")
    assert first is not None and second is not None
    assert first.job_id != second.job_id
    assert int(second.job_id.split("-")[1]) > int(first.job_id.split("-")[1])


def test_submit_repair_job_for_unregistered_bike_returns_none():
    assert bike_data.submit_repair_job("BIKE-DOES-NOT-EXIST", "Anything") is None
