import pytest

from app import create_app
from models import User, db


@pytest.fixture()
def client():
    app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "SECRET_KEY": "test"})
    with app.app_context():
        db.drop_all()
        db.create_all()
        user = User(username="tester")
        user.set_password("password")
        db.session.add(user)
        db.session.commit()
    with app.test_client() as client:
        client.post("/login", data={"username": "tester", "password": "password"})
        yield client


def test_authenticated_user_can_create_log(client):
    response = client.post("/logs", json={"level": "ERROR", "service": "api", "message": "Connection failed"})
    assert response.status_code == 201
    assert response.json["level"] == "ERROR"


def test_invalid_log_is_rejected(client):
    response = client.post("/logs", json={"level": "INVALID", "service": "api"})
    assert response.status_code == 400


def test_analytics_returns_chart_data(client):
    client.post("/logs", json={"level": "INFO", "service": "worker", "message": "Started"})
    response = client.get("/api/analytics")
    assert response.status_code == 200
    assert response.json["levels"]["INFO"] == 1


def test_user_can_register_and_download_report(client):
    client.get("/logout")
    response = client.post("/register", data={"username": "newuser", "password": "password"}, follow_redirects=True)
    assert b"Account created" in response.data
    report = client.get("/reports/download")
    assert report.status_code == 200
    assert report.headers["Content-Type"].startswith("text/plain")
