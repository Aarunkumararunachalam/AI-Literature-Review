from tests.conftest import register_and_auth_header


def test_project_crud_and_user_isolation(test_env):
    client, _ = test_env
    headers_a, _ = register_and_auth_header(client, "User A", "a@uni.edu")
    headers_b, _ = register_and_auth_header(client, "User B", "b@uni.edu")

    # Create
    created = client.post(
        "/api/projects",
        json={
            "title": "AI in Oncology",
            "research_topic": "Deep learning histopathology",
            "description": "Review of CNN and ViT approaches",
        },
        headers=headers_a,
    )
    assert created.status_code == 201
    proj_id = created.json()["id"]

    # List for A vs B
    list_a = client.get("/api/projects", headers=headers_a)
    assert list_a.status_code == 200
    assert len(list_a.json()) == 1

    list_b = client.get("/api/projects", headers=headers_b)
    assert list_b.status_code == 200
    assert len(list_b.json()) == 0

    # User B forbidden to get/update/delete User A's project
    assert client.get(f"/api/projects/{proj_id}", headers=headers_b).status_code == 403
    assert (
        client.put(f"/api/projects/{proj_id}", json={"title": "Hijacked"}, headers=headers_b).status_code == 403
    )
    assert client.delete(f"/api/projects/{proj_id}", headers=headers_b).status_code == 403

    # Update by A
    upd = client.put(
        f"/api/projects/{proj_id}",
        json={"title": "AI in Oncology Updated"},
        headers=headers_a,
    )
    assert upd.status_code == 200
    assert upd.json()["title"] == "AI in Oncology Updated"

    # Delete by A
    dele = client.delete(f"/api/projects/{proj_id}", headers=headers_a)
    assert dele.status_code == 200
    assert client.get(f"/api/projects/{proj_id}", headers=headers_a).status_code == 404
