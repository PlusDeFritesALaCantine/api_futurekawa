from tests.conftest import add_batch, add_measurement, days_ago


# --- Reference -------------------------------------------------------------

def test_countries_and_partial_update(client, world):
    assert [c["name"] for c in client.get("/countries").json()] == ["Brazil", "Ecuador"]
    r = client.patch("/countries/1", json={"temperature_threshold": 4})
    assert r.status_code == 200
    assert r.json()["temperature_threshold"] == 4
    assert r.json()["ideal_temperature"] == 29  # untouched
    assert client.patch("/countries/1", json={}).status_code == 400
    assert client.get("/countries/99").status_code == 404
    assert client.patch("/countries/1", json={"manager_email": "nope"}).status_code == 422


def test_reference_lists_filter_by_parent(client, world):
    assert [w["id"] for w in client.get("/warehouses?country_id=2").json()] == [2]
    assert [f["name"] for f in client.get("/farms?country_id=1").json()] == ["Fazenda"]
    assert client.get("/sensors?warehouse_id=1").json()[0]["mqtt_topic"] == "bresil/entrepot1/mesures"


# --- Batches ---------------------------------------------------------------

def test_create_batch_returns_nested_objects(client, world):
    r = client.post("/batches", json={"code": " LOT-BR-002 ", "storage_date": days_ago(5).isoformat(), "warehouse_id": 1, "farm_id": 1})
    assert r.status_code == 201
    body = r.json()
    assert isinstance(body["id"], int)
    assert body["code"] == "LOT-BR-002"
    assert body["status"] == "ok"
    assert body["warehouse"]["country_id"] == 1
    assert body["farm"]["name"] == "Fazenda"


def test_create_batch_rejects_bad_references(client, world):
    date = days_ago(5).isoformat()
    assert client.post("/batches", json={"code": "LOT-X", "storage_date": date, "warehouse_id": 9, "farm_id": 1}).status_code == 422
    assert client.post("/batches", json={"code": "LOT-X", "storage_date": date, "warehouse_id": 1, "farm_id": 9}).status_code == 422
    # Brazilian warehouse + Ecuadorian farm
    assert client.post("/batches", json={"code": "LOT-X", "storage_date": date, "warehouse_id": 1, "farm_id": 2}).status_code == 422


def test_create_batch_rejects_duplicate_code(client, db, world):
    add_batch(db, code="LOT-BR-001")
    r = client.post("/batches", json={"code": "LOT-BR-001", "storage_date": days_ago(5).isoformat(), "warehouse_id": 1, "farm_id": 1})
    assert r.status_code == 409
    assert client.post("/batches", json={"code": "", "storage_date": days_ago(5).isoformat(), "warehouse_id": 1, "farm_id": 1}).status_code == 422


def test_batch_status_expires_after_365_days(client, db, world):
    old = add_batch(db, age_days=400)
    fresh = add_batch(db, age_days=10)
    by_id = {b["id"]: b["status"] for b in client.get("/batches").json()}
    assert by_id == {old.id: "expired", fresh.id: "ok"}


def test_list_batches_by_country_fifo(client, db, world):
    newer = add_batch(db, age_days=3)
    older = add_batch(db, age_days=30)
    add_batch(db, warehouse_id=2, farm_id=2)
    assert [b["id"] for b in client.get("/batches?country_id=1").json()] == [older.id, newer.id]


def test_patch_batch_is_partial_and_recomputes_status(client, db, world):
    batch = add_batch(db, age_days=10)
    r = client.patch(f"/batches/{batch.id}", json={"storage_date": days_ago(500).isoformat()})
    assert r.status_code == 200
    assert r.json()["status"] == "expired"
    assert r.json()["farm_id"] == 1
    assert client.patch(f"/batches/{batch.id}", json={}).status_code == 400
    assert client.patch("/batches/999", json={"farm_id": 1}).status_code == 404


def test_delete_batch_keeps_its_measurements(client, db, world):
    batch = add_batch(db)
    m = add_measurement(db, batch_id=batch.id)
    assert client.get(f"/batches/{batch.id}/measurements").json()[0]["id"] == m.id
    assert client.delete(f"/batches/{batch.id}").status_code == 204
    assert client.get(f"/batches/{batch.id}").status_code == 404
    db.expire_all()
    assert db.get(type(m), m.id).batch_id is None


# --- Measurements ----------------------------------------------------------

def test_measurements_paginated_and_filtered(client, db, world):
    for i in range(5):
        add_measurement(db, sensor_id=1, minutes_ago=i)
    add_measurement(db, sensor_id=2)
    page = client.get("/measurements?country_id=1&limit=2&offset=1").json()
    assert page["total"] == 5
    assert len(page["items"]) == 2
    assert page["items"][0]["sensor"]["warehouse_id"] == 1
    assert client.get("/measurements?warehouse_id=2").json()["total"] == 1
    assert client.get("/measurements?limit=99999").status_code == 422


def test_latest_is_one_reading_per_sensor(client, db, world):
    add_measurement(db, sensor_id=1, temperature=20, minutes_ago=10)
    latest_br = add_measurement(db, sensor_id=1, temperature=30)
    add_measurement(db, sensor_id=2)
    assert {m["id"] for m in client.get("/measurements/latest?country_id=1").json()} == {latest_br.id}
    assert len(client.get("/measurements/latest").json()) == 2


# --- Alerts: computed view --------------------------------------------------

def test_current_alerts(client, db, world):
    add_batch(db, age_days=400)
    add_measurement(db, sensor_id=1, temperature=29, humidity=55, minutes_ago=5)
    add_measurement(db, sensor_id=1, temperature=40, humidity=55)  # latest: +11 °C -> critical
    add_measurement(db, sensor_id=2, temperature=31, humidity=60)  # Ecuador fine
    body = client.get("/alerts?country_id=1").json()
    assert len(body["problematic_batches"]) == 1
    assert body["problematic_batches"][0]["reason"].startswith("Batch #")
    [measurement_alert] = body["out_of_range_measurements"]
    assert measurement_alert["severity"] == "critical"
    assert measurement_alert["measurement"]["temperature"] == 40
    assert client.get("/alerts?country_id=2").json() == {"problematic_batches": [], "out_of_range_measurements": []}
