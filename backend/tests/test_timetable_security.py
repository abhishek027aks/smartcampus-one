from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def test_timetable_list_requires_authentication():
    response = client.get("/api/timetables")

    assert response.status_code == 401


def test_timetable_create_requires_authentication():
    response = client.post(
        "/api/timetables",
        json={
            "section_id": 1,
            "subject_id": 1,
            "teacher_id": 1,
            "room_id": 1,
            "day_of_week": 1,
            "start_time": "09:00:00",
            "end_time": "10:00:00",
            "period_number": 1,
        },
    )

    assert response.status_code == 401
