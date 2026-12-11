"""Explicit cloud transport doubles for offline business integration checks."""
import pytest
from oge_business_helper import service_result


@pytest.fixture
def cloud_business_transport(monkeypatch):
    from oge_main.infrastructure import oge_irrigation as business
    submissions = []

    def submit(credentials, payload):
        submissions.append(payload)
        return 'job-business-test-'+str(len(submissions)), service_result(payload)

    monkeypatch.setattr(business, 'submit_run', submit)
    return submissions
