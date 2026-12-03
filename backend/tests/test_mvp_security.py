from datetime import datetime, timedelta

import pytest

from app.api.routes import attendance as attendance_route
from app.core.security import create_access_token, hash_password
from app.models import (
    AttendanceRecord,
    AttendanceSession,
    AuditLog,
    College,
    Course,
    Department,
    Notification,
    Room,
    Section,
    Student,
    Subject,
    Teacher,
    TeacherSection,
    TeacherSubject,
    Timetable,
    User,
)


def auth(user):
    token = create_access_token({"sub": str(user.id), "role": user.role})
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def campus(db_session):
    college_a = College(college_code="AUDIT-A", name="Audit College A")
    college_b = College(college_code="AUDIT-B", name="Audit College B")
    db_session.add_all([college_a, college_b])
    db_session.flush()

    def user(name, email, role, college):
        item = User(
            full_name=name,
            email=email,
            password_hash=hash_password("AuditPass123!"),
            role=role,
            college_id=college.id,
        )
        db_session.add(item)
        db_session.flush()
        return item

    admin_a = user("Admin A", "audit-admin-a@example.test", "college_admin", college_a)
    admin_b = user("Admin B", "audit-admin-b@example.test", "college_admin", college_b)
    teacher_user_a = user("Teacher A", "audit-teacher-a@example.test", "teacher", college_a)
    teacher_user_a2 = user("Teacher A2", "audit-teacher-a2@example.test", "teacher", college_a)
    student_user_a = user("Student A", "audit-student-a@example.test", "student", college_a)
    student_user_a2 = user("Student A2", "audit-student-a2@example.test", "student", college_a)
    student_user_b = user("Student B", "audit-student-b@example.test", "student", college_b)

    dep_a = Department(college_id=college_a.id, name="Computing A", code="AUD-A")
    dep_b = Department(college_id=college_b.id, name="Computing B", code="AUD-B")
    db_session.add_all([dep_a, dep_b])
    db_session.flush()
    course_a = Course(college_id=college_a.id, department_id=dep_a.id, name="BCA A", code="BCAA", duration_years=3)
    course_b = Course(college_id=college_b.id, department_id=dep_b.id, name="BCA B", code="BCAB", duration_years=3)
    db_session.add_all([course_a, course_b])
    db_session.flush()
    section_a = Section(college_id=college_a.id, course_id=course_a.id, name="A1", semester=1, academic_year="2026-27", capacity=50)
    section_a2 = Section(college_id=college_a.id, course_id=course_a.id, name="A2", semester=1, academic_year="2026-27", capacity=50)
    section_b = Section(college_id=college_b.id, course_id=course_b.id, name="B1", semester=1, academic_year="2026-27", capacity=50)
    db_session.add_all([section_a, section_a2, section_b])
    db_session.flush()
    subject_a = Subject(college_id=college_a.id, department_id=dep_a.id, course_id=course_a.id, code="AUD101", name="Audit Subject A", semester=1, credits=3, subject_type="theory")
    subject_b = Subject(college_id=college_b.id, department_id=dep_b.id, course_id=course_b.id, code="AUD201", name="Audit Subject B", semester=1, credits=3, subject_type="theory")
    db_session.add_all([subject_a, subject_b])
    db_session.flush()
    room_a = Room(college_id=college_a.id, room_number="AUD-R1", capacity=60, is_lab=False)
    room_b = Room(college_id=college_b.id, room_number="AUD-R2", capacity=60, is_lab=False)
    db_session.add_all([room_a, room_b])
    db_session.flush()
    teacher_a = Teacher(user_id=teacher_user_a.id, college_id=college_a.id, department_id=dep_a.id, employee_id="AUD-TA")
    teacher_a2 = Teacher(user_id=teacher_user_a2.id, college_id=college_a.id, department_id=dep_a.id, employee_id="AUD-TA2")
    db_session.add_all([teacher_a, teacher_a2])
    db_session.flush()
    db_session.add_all([
        TeacherSubject(teacher_id=teacher_a.id, subject_id=subject_a.id),
        TeacherSubject(teacher_id=teacher_a2.id, subject_id=subject_a.id),
        TeacherSection(teacher_id=teacher_a.id, section_id=section_a.id),
        TeacherSection(teacher_id=teacher_a2.id, section_id=section_a2.id),
    ])
    student_a = Student(user_id=student_user_a.id, college_id=college_a.id, course_id=course_a.id, section_id=section_a.id, enrollment_number="AUD-ST-A", admission_year=2026, current_semester=1)
    student_a2 = Student(user_id=student_user_a2.id, college_id=college_a.id, course_id=course_a.id, section_id=section_a2.id, enrollment_number="AUD-ST-A2", admission_year=2026, current_semester=1)
    student_b = Student(user_id=student_user_b.id, college_id=college_b.id, course_id=course_b.id, section_id=section_b.id, enrollment_number="AUD-ST-B", admission_year=2026, current_semester=1)
    db_session.add_all([student_a, student_a2, student_b])
    db_session.flush()
    timetable_a = Timetable(college_id=college_a.id, section_id=section_a.id, subject_id=subject_a.id, teacher_id=teacher_a.id, room_id=room_a.id, day_of_week=1, start_time="09:00", end_time="10:00", period_number=1)
    timetable_a2 = Timetable(college_id=college_a.id, section_id=section_a2.id, subject_id=subject_a.id, teacher_id=teacher_a2.id, room_id=room_a.id, day_of_week=2, start_time="09:00", end_time="10:00", period_number=1)
    db_session.add_all([timetable_a, timetable_a2])
    db_session.flush()
    session_a = AttendanceSession(college_id=college_a.id, section_id=section_a.id, subject_id=subject_a.id, teacher_id=teacher_a.id, session_code="123456", started_at=datetime.utcnow(), expires_at=datetime.utcnow() + timedelta(minutes=10), is_active=True)
    db_session.add(session_a)
    db_session.flush()
    db_session.add(AttendanceRecord(college_id=college_a.id, session_id=session_a.id, student_id=student_a.id, status="present", verification_method="manual"))
    notification_a = Notification(college_id=college_a.id, user_id=student_user_a.id, title="A", message="A message", notification_type="test")
    notification_b = Notification(college_id=college_b.id, user_id=student_user_b.id, title="B", message="B message", notification_type="test")
    db_session.add_all([notification_a, notification_b])
    db_session.commit()
    return locals()


def test_authentication_rejects_invalid_missing_and_expired_tokens(client, campus):
    login = client.post("/api/auth/login", data={"username": campus["admin_a"].email, "password": "AuditPass123!"})
    assert login.status_code == 200
    assert "password" not in login.text.lower()
    assert client.post("/api/auth/login", data={"username": campus["admin_a"].email, "password": "wrong"}).status_code == 401
    assert client.get("/api/admin/catalog").status_code == 401
    assert client.get("/api/admin/catalog", headers={"Authorization": "Bearer malformed"}).status_code == 401
    expired = create_access_token({"sub": str(campus["admin_a"].id)}, expires_minutes=-1)
    assert client.get("/api/admin/catalog", headers={"Authorization": f"Bearer {expired}"}).status_code == 401


def test_role_is_loaded_from_database_not_jwt_claim(client, campus):
    forged = create_access_token({"sub": str(campus["student_user_a"].id), "role": "college_admin", "college_id": str(campus["college_b"].id)})
    response = client.get("/api/admin/catalog", headers={"Authorization": f"Bearer {forged}"})
    assert response.status_code == 403


def test_tenant_scoped_catalog_timetable_and_reports(client, campus):
    assert client.get("/api/admin/catalog", headers=auth(campus["admin_a"])).json()["departments"][0]["id"] == campus["dep_a"].id
    assert client.get(f"/api/timetables?college_id={campus['college_b'].id}", headers=auth(campus["admin_a"])).status_code == 403
    assert client.get(f"/api/timetables/{campus['timetable_a2'].id}", headers=auth(campus["admin_a"])).status_code == 200
    assert client.get(f"/api/reports/students/{campus['student_b'].id}/attendance", headers=auth(campus["admin_a"])).status_code == 404
    forged_body = {"college_id": campus["college_b"].id, "section_id": campus["section_b"].id, "subject_id": campus["subject_b"].id, "teacher_id": campus["teacher_a"].id, "room_id": campus["room_b"].id, "day_of_week": 3, "start_time": "11:00", "end_time": "12:00", "period_number": 2}
    assert client.post("/api/timetables", json=forged_body, headers=auth(campus["admin_a"])).status_code == 403


def test_teacher_scope_for_sections_sessions_and_reports(client, campus):
    teacher_headers = auth(campus["teacher_user_a"])
    sections = client.get("/api/teachers/me/sections", headers=teacher_headers)
    assert sections.status_code == 200
    assert [row["id"] for row in sections.json()] == [campus["section_a"].id]
    assert [row["id"] for row in client.get("/api/timetables", headers=teacher_headers).json()] == [campus["timetable_a"].id]
    assert client.get(f"/api/timetables/{campus['timetable_a2'].id}", headers=teacher_headers).status_code == 403
    assert client.get(f"/api/attendance/sessions/{campus['session_a'].id}", headers=auth(campus["teacher_user_a2"])).status_code == 403
    assert client.get(f"/api/reports/students/{campus['student_a2'].id}/attendance", headers=teacher_headers).status_code == 403
    assert client.get(f"/api/reports/students/{campus['student_a'].id}/attendance", headers=teacher_headers).status_code == 200
    assert client.post("/api/admin/departments", json={"name": "Blocked", "code": "NO"}, headers=teacher_headers).status_code == 403


def test_student_scope_notifications_attendance_and_reports(client, campus):
    student_headers = auth(campus["student_user_a"])
    assert client.get("/api/reports/me/attendance", headers=student_headers).status_code == 200
    notifications = client.get("/api/notifications", headers=student_headers)
    assert notifications.status_code == 200
    assert [item["id"] for item in notifications.json()] == [campus["notification_a"].id]
    assert client.post(f"/api/notifications/{campus['notification_b'].id}/read", headers=student_headers).status_code == 404
    assert client.post(f"/api/attendance/sessions/{campus['session_a'].id}/manual", json={"entries": [{"student_id": campus["student_a"].id, "status": "present"}]}, headers=student_headers).status_code == 403
    assert client.get(f"/api/attendance/sessions/{campus['session_a'].id}", headers=auth(campus["student_user_a2"])).status_code == 403


def test_manual_attendance_creates_audit_and_notification(client, campus, db_session):
    response = client.post(f"/api/attendance/sessions/{campus['session_a'].id}/manual", json={"entries": [{"student_id": campus["student_a"].id, "status": "absent", "notes": "Audit test"}]}, headers=auth(campus["teacher_user_a"]))
    assert response.status_code == 200
    record = db_session.query(AttendanceRecord).filter_by(session_id=campus["session_a"].id, student_id=campus["student_a"].id).one()
    assert record.status == "absent"
    audit = db_session.query(AuditLog).filter_by(action="attendance.manual_updated", actor_user_id=campus["teacher_user_a"].id).one()
    assert audit.college_id == campus["college_a"].id
    assert "password" not in (audit.details or "").lower()
    assert db_session.query(Notification).filter_by(user_id=campus["student_user_a"].id, notification_type="attendance").count() == 1


def test_student_can_mark_own_attendance_not_another_student(client, campus, monkeypatch, tmp_path):
    storage = tmp_path / "storage" / "attendance"
    storage.mkdir(parents=True)
    monkeypatch.setattr(attendance_route, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(attendance_route, "STORAGE_DIR", storage)
    response = client.post(
        f"/api/attendance/sessions/{campus['session_a'].id}/mark",
        data={"session_code": "123456", "device_session_id": "audit-device"},
        files={"photo": ("proof.jpg", b"\xff\xd8\xffaudit", "image/jpeg")},
        headers=auth(campus["student_user_a"]),
    )
    assert response.status_code == 409  # seeded record proves duplicate protection
    assert client.post(
        f"/api/attendance/sessions/{campus['session_a'].id}/mark",
        data={"session_code": "123456", "device_session_id": "audit-device-2"},
        files={"photo": ("proof.jpg", b"\xff\xd8\xffaudit", "image/jpeg")},
        headers=auth(campus["student_user_a2"]),
    ).status_code == 403


def test_timetable_conflicts_and_teacher_session_assignment(client, campus):
    admin_headers = auth(campus["admin_a"])
    conflicting = {
        "section_id": campus["section_a"].id,
        "subject_id": campus["subject_a"].id,
        "teacher_id": campus["teacher_a"].id,
        "room_id": campus["room_a"].id,
        "day_of_week": 1,
        "start_time": "09:30",
        "end_time": "10:30",
        "period_number": 2,
    }
    response = client.post("/api/timetables", json=conflicting, headers=admin_headers)
    assert response.status_code == 409
    assert "Teacher" in str(response.json()["detail"])
    unauthorized_section = client.post(
        "/api/attendance/sessions/start",
        params={
            "section_id": campus["section_a2"].id,
            "subject_id": campus["subject_a"].id,
            "teacher_id": campus["teacher_a"].id,
        },
        headers=auth(campus["teacher_user_a"]),
    )
    assert unauthorized_section.status_code == 403


def test_academic_crud_is_tenant_scoped_and_soft_deletes(client, campus):
    admin_a = auth(campus["admin_a"])
    admin_b = auth(campus["admin_b"])
    department_id = campus["dep_a"].id
    assert client.get(f"/api/admin/departments/{department_id}", headers=admin_a).status_code == 200
    assert client.get(f"/api/admin/departments/{department_id}", headers=admin_b).status_code == 404
    update = client.put(f"/api/admin/departments/{department_id}", json={"name": "Updated Computing"}, headers=admin_a)
    assert update.status_code == 200
    assert update.json()["record"]["name"] == "Updated Computing"
    assert client.put(f"/api/admin/departments/{department_id}", json={"college_id": campus["college_b"].id}, headers=admin_a).status_code == 400
    assert client.delete(f"/api/admin/departments/{department_id}", headers=admin_b).status_code == 404
    assert client.delete(f"/api/admin/departments/{department_id}", headers=admin_a).status_code == 200
    catalog = client.get("/api/admin/catalog", headers=admin_a).json()
    assert department_id not in [item["id"] for item in catalog["departments"]]


def test_teacher_assignments_are_tenant_scoped_and_unique(client, campus):
    admin_a = auth(campus["admin_a"])
    body = {"teacher_id": campus["teacher_a"].id, "target_id": campus["subject_a"].id}
    assert client.post("/api/admin/teacher-subjects", json=body, headers=admin_a).status_code == 409
    foreign_subject = {"teacher_id": campus["teacher_a"].id, "target_id": campus["subject_b"].id}
    assert client.post("/api/admin/teacher-subjects", json=foreign_subject, headers=admin_a).status_code == 400
    duplicate_section = {"teacher_id": campus["teacher_a"].id, "target_id": campus["section_a"].id}
    assert client.post("/api/admin/teacher-sections", json=duplicate_section, headers=admin_a).status_code == 409


def test_admin_management_validates_updates_and_routes_users_list(client, campus):
    headers = auth(campus["admin_a"])
    assert client.get("/api/admin/users/list", headers=headers).status_code == 200
    department = campus["dep_a"]
    path = f"/api/admin/departments/{department.id}"
    assert client.put(path, json={"name": None}, headers=headers).status_code == 422
    assert client.put(path, json={"name": "Applied Computing"}, headers=headers).status_code == 200
    audit = client.get("/api/admin/audit", headers=headers).json()
    assert any(event["entity_id"] == department.id and event["action"] == "departments.updated" for event in audit)
    assert client.post(f"/api/admin/users/{campus['admin_a'].id}/status?is_active=false", headers=headers).status_code == 400


def test_platform_onboarding_and_college_suspension(client, db_session, campus):
    platform = User(full_name="Platform Admin", email="audit-platform@example.test",
                    password_hash="unused-in-this-test", role="super_admin")
    db_session.add(platform)
    db_session.flush()
    headers = auth(platform)
    response = client.post("/api/platform/colleges", json={
        "name": "Test New College", "college_code": " audit-new ", "email": "NEW@example.test",
    }, headers=headers)
    assert response.status_code == 201, response.text
    college = response.json()["college"]
    assert college["college_code"] == "AUDIT-NEW"
    password = "TestAdminPass123"
    response = client.post(f"/api/platform/colleges/{college['id']}/admins", json={
        "full_name": "New Admin", "email": "new-campus-admin@example.test", "password": password,
    }, headers=headers)
    assert response.status_code == 201, response.text
    login = client.post("/api/auth/login", data={"username": "new-campus-admin@example.test", "password": password})
    assert login.status_code == 200
    admin_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    assert client.get("/api/admin/catalog", headers=admin_headers).status_code == 200
    assert client.post(f"/api/platform/colleges/{college['id']}/status?is_active=false", headers=headers).status_code == 200
    assert client.get("/api/admin/catalog", headers=admin_headers).status_code == 401


def test_timetable_generation_preserves_existing_slots_and_can_be_retried(client, campus):
    payload = {"section_id": campus["section_a"].id, "lessons_per_subject": 2,
               "start_time": "09:00", "end_time": "11:00", "last_weekday": 2}
    admin = auth(campus["admin_a"])
    assert client.post("/api/timetables/generate", json=payload, headers=auth(campus["admin_b"])).status_code == 404
    response = client.post("/api/timetables/generate", json=payload, headers=admin)
    assert response.status_code == 201, response.text
    entry, = response.json()["entries"]
    assert entry["start_time"] == "10:00:00"
    assert entry["teacher_id"] == campus["teacher_a"].id
    assert client.post("/api/timetables/generate", json=payload, headers=admin).json()["created"] == 0
    impossible = dict(payload, lessons_per_subject=10)
    assert client.post("/api/timetables/generate", json=impossible, headers=admin).status_code == 409
    assert len(client.get("/api/timetables", headers=admin).json()) == 3
