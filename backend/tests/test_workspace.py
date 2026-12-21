from base64 import b64decode

import pytest

import cv2
import numpy as np
from tests.auth_helpers import auth_headers


@pytest.mark.parametrize("resource", ["workspace/overview", "workspace/reviews", "synthetic-samples/A"])
def test_workspace_requires_token(api_client, resource):
    client, _ = api_client
    assert client.get("/api/v1/" + resource).status_code == 401


def test_generated_samples_only(api_client):
    client, _ = api_client
    sample = "/api/v1/synthetic-samples/"
    auth = auth_headers(client)
    assert client.get(sample + "A", headers=auth_headers(client, "viewer")).status_code == 403
    assert client.get(sample + "anything", headers=auth).status_code == 422
    assert client.post(sample + "A", headers=auth).status_code == 405
    response = client.get(sample + "B", headers=auth)
    assert set(response.json()) == {"sample", "frames"}
    assert response.headers["cache-control"] == "no-store"
    frames = response.json()["frames"]
    assert len(frames) == 8
    assert cv2.imdecode(np.frombuffer(b64decode(frames[5].split(",")[1]), np.uint8), cv2.IMREAD_GRAYSCALE).shape == (64, 256)
    assert frames[6] != frames[5] and frames[2] != frames[3]
    assert response.json() == client.get(sample + "B", headers=auth).json()


def test_walkthrough_counts_search_and_audit(api_client):
    client, _ = api_client
    auth = auth_headers(client)
    overview = "/api/v1/workspace/overview"
    before = client.get(overview, headers=auth).json()
    assert before["processing"] == {} and before["disposable"] is False
    assert before["alerts"] == [] and before["counts"]["resolved"] == 0
    assert len(before["trend"]) == 14
    for index, sample in enumerate(("A", "B", "A", "poor")):
        record = client.post("/api/v1/registrations", headers=auth, json={"synthetic_voter_id": f"IV-NEW00{index}"}).json()
        frames = client.get("/api/v1/synthetic-samples/" + sample, headers=auth).json()["frames"]
        upload = client.post(f"/api/v1/registrations/{record['id']}/iris-enrollments",
                             files={"file": ("sample.png", b64decode(frames[0].split(",")[1]), "image/png")},
                             data={"eye_side": "left"}, headers=auth)
        if index == 3:
            assert upload.status_code == 422
            assert upload.json()["detail"]["enrollment"]["failure_code"] == "LOW_QUALITY"
        else:
            assert upload.status_code == 201
            outcome = client.get(f"/api/v1/iris-enrollments/{upload.json()['id']}/matching-status", headers=auth).json()
            assert outcome["potential_match_count"] == int(index == 2)
            assert outcome["comparison_count"] == index
    url = "/api/v1/duplicate-alerts"
    assert not client.get(url + "?eye=right", headers=auth).json()
    assert not client.get(url + "?search=IV-NEW001", headers=auth).json()
    assert client.get(url + "?search=%25", headers=auth).status_code == 422
    alert, = client.get(url + "?search=iv-new000&eye=left", headers=auth).json()
    for ref, field in (("A", "id"), ("E", "enrollment_id")):
        assert client.get(url + f"?search={ref}-{alert[field]}", headers=auth).json() == [alert]
        assert client.get(url + f"?search={ref}-999", headers=auth).json() == []
    assert alert["query_registration"]["synthetic_voter_id"] == "IV-NEW002" and alert["score"] == 0
    assert client.patch(f"{url}/{alert['id']}/review", headers=auth, json={
        "status": "DISMISSED", "expected_revision": alert["revision"], "note": "Synthetic exercise completed."
    }).status_code == 200
    audit = client.get("/api/v1/workspace/reviews", headers=auth).json()
    assert len(audit) == 1 and audit[0]["new_status"] == "DISMISSED"
    assert client.get("/api/v1/workspace/reviews?before_id=" + str(audit[0]["id"]), headers=auth).json() == []
    status = client.get(overview, headers=auth_headers(client, "viewer")).json()
    assert not status["recent"]
    assert status["comparisons"] == 3 and status["counts"]["resolved"] == 1
    assert status["processing"] == {"PROCESSED": 3, "FAILED": 1}
    assert status["trend"][-1]["count"] == 5
    assert status["failures"] == {"LOW_QUALITY": 1}
    assert "ciphertext" not in str(status)
