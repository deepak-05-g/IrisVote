from tests.auth_helpers import auth_headers


def test_registration_cursor_preserves_position_when_new_row_arrives(api_client):
    client, _ = api_client
    url = "/api/v1/registrations"
    reviewer = auth_headers(client)
    for suffix in ("PG0001", "PG0002", "PG0003"):
        assert client.post(url, headers=reviewer, json={"synthetic_voter_id": f"IV-{suffix}"}).status_code == 201
    page = client.get(url, headers=reviewer, params={"search": "iv-pg", "limit": 2}).json()
    assert [item["synthetic_voter_id"] for item in page] == ["IV-PG0003", "IV-PG0002"]
    assert client.post(url, headers=reviewer, json={"synthetic_voter_id": "IV-PG0004"}).status_code == 201
    older = client.get(url, headers=reviewer, params={"search": "iv-pg", "before_id": page[-1]["id"]}).json()
    assert [item["synthetic_voter_id"] for item in older] == ["IV-PG0001"]
    assert client.get(url, headers=auth_headers(client, "viewer"), params={"search": "IV-PG"}).status_code == 403
