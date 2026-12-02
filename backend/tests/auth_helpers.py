from fastapi.testclient import TestClient

TEST_OFFICER_PASSWORD = "Stage6-Test-Password-Only"


class AuthenticatedTestClient(TestClient):
    officer_headers: dict[str, dict[str, str]]


def auth_headers(
    client: AuthenticatedTestClient,
    username: str = "reviewer",
) -> dict[str, str]:
    if username not in client.officer_headers:
        response = client.post(
            "/api/v1/auth/login",
            json={"username": username, "password": TEST_OFFICER_PASSWORD},
        )
        assert response.status_code == 200
        client.officer_headers[username] = {
            "Authorization": f"Bearer {response.json()['access_token']}"
        }
    return client.officer_headers[username]
