"""Einchecken über die API, eine Strecke ohne Umstieg"""

from conftest import at, login


def test_check_in_until_the_month(client, h, line):
    h.world.train(line, "101", at(6, 0), delays=25)
    h.watch(line)
    h.run_until(at(6, 30))
    ends = {"from": line.stations[0].eva, "to": line.stations[-1].eva}
    assert client.get("/api/live", params={"from": ends["to"], "to": ends["from"]}).json() == []
    (t,) = client.get("/api/live", params=ends).json()
    detail = client.get("/api/live/trip", params={"id": t["id"]}).json()
    assert detail["questions"] == [] and detail["from"]["eva"] == ends["from"]

    c = client.post("/api/checkins", json={"trip": t["id"]}).json()
    assert (c["state"], c["from"]["eva"], c["to"]["eva"]) == ("active", ends["from"], ends["to"])
    assert client.post("/api/checkins", json={"trip": t["id"]}).status_code == 409
    assert client.post("/api/checkins", json={"trip": "a-b-1-1"}).status_code == 404
    assert client.get("/api/live/trip", params={"id": "quatsch"}).status_code == 404

    h.run_until(at(8, 0))
    (done,) = client.get("/api/checkins").json()
    assert (done["state"], done["trip"]["delay_min"]) == ("done", 25)
    assert client.get("/api/delays").json()["cases"][0]["arr_delay_min"] == 25
    assert client.post(f"/api/checkins/{c['id']}/arrival", json={"arrival": 1}).status_code == 404
    assert client.delete(f"/api/checkins/{c['id']}").status_code == 204
    assert client.get("/api/checkins").json() == []
    assert client.delete(f"/api/checkins/{c['id']}").status_code == 404


def test_belongs_to_the_user(client, h, line, db, clock):
    h.world.train(line, "101", at(6, 0), delays=25)
    h.watch(line)
    h.run_until(at(6, 30))
    ends = {"from": line.stations[0].eva, "to": line.stations[-1].eva}
    (t,) = client.get("/api/live", params=ends).json()
    c = client.post("/api/checkins", json={"trip": t["id"]}).json()
    login(client, db, clock, "Andere", is_admin=False)
    assert client.get("/api/live", params=ends).json() == client.get("/api/checkins").json() == []
    assert client.delete(f"/api/checkins/{c['id']}").status_code == 404
