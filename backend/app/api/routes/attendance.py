from datetime import datetime, timedelta
from pathlib import Path
import secrets

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.routes.auth import get_current_user, require_roles
from app.core.database import get_db
from app.models import (
    AttendanceRecord,
    AttendanceSession,
    Section,
    Student,
    Subject,
    Teacher,
    TeacherSection,
    Timetable,
    Notification,
)
from app.services.audit import log_action


router = APIRouter(prefix="/attendance", tags=["Attendance"])

PROJECT_ROOT = Path(__file__).resolve().parents[3]
STORAGE_DIR = PROJECT_ROOT / "storage" / "attendance"
STORAGE_DIR.mkdir(parents=True, exist_ok=True)


def generate_session_code() -> str:
    return str(secrets.randbelow(900000) + 100000)


class ManualAttendanceEntry(BaseModel):
    student_id: int = Field(gt=0)
    status: str = "present"
    notes: str | None = Field(default=None, max_length=500)


class ManualAttendancePayload(BaseModel):
    entries: list[ManualAttendanceEntry] = Field(min_length=1, max_length=500)


@router.post("/sessions/start")
def start_attendance_session(
    section_id: int,
    subject_id: int,
    teacher_id: int,
    duration_minutes: int = 5,
    db: Session = Depends(get_db),
    current_user=Depends(
        require_roles("teacher", "college_admin", "super_admin")
    ),
):
    if duration_minutes < 1 or duration_minutes > 60:
        raise HTTPException(
            status_code=400,
            detail="duration_minutes must be between 1 and 60.",
        )

    teacher = db.query(Teacher).filter(
        Teacher.id == teacher_id,
        Teacher.college_id == current_user.college_id,
        Teacher.is_active.is_(True),
    ).first()

    section = db.query(Section).filter(
        Section.id == section_id,
        Section.college_id == current_user.college_id,
        Section.is_active.is_(True),
    ).first()

    subject = db.query(Subject).filter(
        Subject.id == subject_id,
        Subject.college_id == current_user.college_id,
        Subject.is_active.is_(True),
    ).first()

    if not teacher:
        raise HTTPException(status_code=404, detail="Teacher not found.")

    if not section:
        raise HTTPException(status_code=404, detail="Section not found.")

    if not subject:
        raise HTTPException(status_code=404, detail="Subject not found.")

    if current_user.role == "teacher" and teacher.user_id != current_user.id:
        raise HTTPException(
            status_code=403,
            detail="Teacher can start attendance only for their own account.",
        )

    if current_user.role == "teacher":
        section_assignment = db.query(TeacherSection).filter(
            TeacherSection.teacher_id == teacher.id,
            TeacherSection.section_id == section_id,
        ).first()
        if not section_assignment:
            raise HTTPException(
                status_code=403,
                detail="Teacher is not assigned to this section.",
            )
        timetable_assignment = db.query(Timetable).filter(
            Timetable.college_id == current_user.college_id,
            Timetable.teacher_id == teacher.id,
            Timetable.section_id == section_id,
            Timetable.subject_id == subject_id,
            Timetable.is_active.is_(True),
        ).first()
        if not timetable_assignment:
            raise HTTPException(
                status_code=403,
                detail="Teacher is not scheduled for this section and subject.",
            )

    # Security: a teacher can start attendance only for a subject
    # that is explicitly assigned to that teacher.
    from app.models import TeacherSubject

    teacher_subject = db.query(TeacherSubject).filter(
        TeacherSubject.teacher_id == teacher.id,
        TeacherSubject.subject_id == subject.id,
    ).first()

    if not teacher_subject:
        raise HTTPException(
            status_code=403,
            detail="Teacher is not assigned to this subject.",
        )

    # Security: the selected subject and section must belong
    # to the same course and semester.
    if subject.course_id != section.course_id:
        raise HTTPException(
            status_code=400,
            detail="Subject and section belong to different courses.",
        )

    if subject.semester != section.semester:
        raise HTTPException(
            status_code=400,
            detail="Subject and section belong to different semesters.",
        )

    now = datetime.utcnow()

    active_session = db.query(AttendanceSession).filter(
        AttendanceSession.college_id == current_user.college_id,
        AttendanceSession.section_id == section_id,
        AttendanceSession.subject_id == subject_id,
        AttendanceSession.teacher_id == teacher_id,
        AttendanceSession.is_active.is_(True),
    ).first()

    if active_session:
        if active_session.expires_at <= now:
            # Security/cleanup: automatically close expired sessions
            # before allowing a new attendance session to start.
            active_session.is_active = False
            active_session.closed_at = now
            db.commit()
        else:
            raise HTTPException(
                status_code=409,
                detail="An active attendance session already exists.",
            )

    expires_at = now + timedelta(minutes=duration_minutes)

    session = AttendanceSession(
        college_id=current_user.college_id,
        section_id=section_id,
        subject_id=subject_id,
        teacher_id=teacher_id,
        session_code=generate_session_code(),
        started_at=now,
        expires_at=expires_at,
        is_active=True,
    )

    db.add(session)
    db.commit()
    db.refresh(session)

    return {
        "message": "Attendance session started.",
        "session_id": session.id,
        "session_code": session.session_code,
        "started_at": session.started_at,
        "expires_at": session.expires_at,
        "is_active": session.is_active,
    }


@router.post("/sessions/{session_id}/close")
def close_attendance_session(
    session_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(
        require_roles("teacher", "college_admin", "super_admin")
    ),
):
    session = db.query(AttendanceSession).filter(
        AttendanceSession.id == session_id,
        AttendanceSession.college_id == current_user.college_id,
    ).first()

    if not session:
        raise HTTPException(
            status_code=404,
            detail="Attendance session not found.",
        )

    if not session.is_active:
        return {
            "message": "Attendance session is already closed.",
            "session_id": session.id,
            "is_active": False,
        }

    if current_user.role == "teacher":
        teacher = db.query(Teacher).filter(
            Teacher.id == session.teacher_id,
            Teacher.user_id == current_user.id,
            Teacher.college_id == current_user.college_id,
            Teacher.is_active.is_(True),
        ).first()

        if not teacher:
            raise HTTPException(
                status_code=403,
                detail="Teacher can close only their own attendance session.",
            )

    session.is_active = False
    session.closed_at = datetime.utcnow()

    db.commit()
    db.refresh(session)

    return {
        "message": "Attendance session closed.",
        "session_id": session.id,
        "closed_at": session.closed_at,
        "is_active": session.is_active,
    }


@router.post("/sessions/{session_id}/manual")
def mark_manual_attendance(
    session_id: int,
    payload: ManualAttendancePayload,
    db: Session = Depends(get_db),
    current_user=Depends(require_roles("teacher", "college_admin", "super_admin")),
):
    session = db.query(AttendanceSession).filter(
        AttendanceSession.id == session_id,
        AttendanceSession.college_id == current_user.college_id,
    ).first()
    if not session:
        raise HTTPException(status_code=404, detail="Attendance session not found.")

    if current_user.role == "teacher":
        teacher = db.query(Teacher).filter(
            Teacher.id == session.teacher_id,
            Teacher.user_id == current_user.id,
            Teacher.college_id == current_user.college_id,
        ).first()
        if not teacher:
            raise HTTPException(status_code=403, detail="Teachers can update only their own sessions.")

    student_ids = [entry.student_id for entry in payload.entries]
    if len(student_ids) != len(set(student_ids)):
        raise HTTPException(status_code=400, detail="Each student can appear only once.")

    entries_by_student = {entry.student_id: entry for entry in payload.entries}
    students = db.query(Student).filter(
        Student.id.in_(student_ids),
        Student.college_id == session.college_id,
        Student.section_id == session.section_id,
        Student.is_active.is_(True),
    ).all()
    if len(students) != len(student_ids):
        raise HTTPException(status_code=400, detail="All students must belong to the session section.")

    accepted_statuses = {"present", "absent", "late"}
    invalid = [entry.status for entry in payload.entries if entry.status not in accepted_statuses]
    if invalid:
        raise HTTPException(status_code=400, detail="Status must be present, absent, or late.")

    existing = {
        record.student_id: record
        for record in db.query(AttendanceRecord).filter(
            AttendanceRecord.session_id == session.id,
            AttendanceRecord.student_id.in_(student_ids),
        ).all()
    }
    updated = 0
    for student in students:
        entry = entries_by_student[student.id]
        record = existing.get(student.id)
        if record:
            record.status = entry.status
            record.notes = entry.notes
            record.verification_method = "manual"
            updated += 1
        else:
            record = AttendanceRecord(
                college_id=session.college_id,
                session_id=session.id,
                student_id=student.id,
                status=entry.status,
                marked_at=datetime.utcnow(),
                notes=entry.notes,
                verification_method="manual",
            )
            db.add(record)
        db.flush()
        log_action(
            db,
            college_id=session.college_id,
            actor_user_id=current_user.id,
            action="attendance.manual_updated",
            entity_type="attendance_record",
            entity_id=record.id,
            details=f"student_id={student.id}; status={entry.status}",
        )

        db.add(Notification(
            college_id=session.college_id,
            user_id=student.user_id,
            title="Attendance updated",
            message=f"Your attendance was marked {entry.status}.",
            notification_type="attendance",
        ))

    db.commit()
    return {"message": "Manual attendance saved.", "created": len(students) - updated, "updated": updated}


@router.post("/sessions/{session_id}/mark")
async def mark_attendance(
    session_id: int,
    session_code: str = Form(...),
    device_session_id: str = Form(...),
    photo: UploadFile = File(...),
    location_latitude: str | None = Form(None),
    location_longitude: str | None = Form(None),
    db: Session = Depends(get_db),
    current_user=Depends(require_roles("student")),
):
    # Security: always scope the session to the logged-in student's college.
    session = db.query(AttendanceSession).filter(
        AttendanceSession.id == session_id,
        AttendanceSession.college_id == current_user.college_id,
        AttendanceSession.is_active.is_(True),
    ).first()

    if not session:
        raise HTTPException(
            status_code=404,
            detail="Attendance session not found or already closed.",
        )

    now = datetime.utcnow()

    # Security: enforce expiry on the server, not only in the frontend.
    if now >= session.expires_at:
        session.is_active = False
        session.closed_at = now
        db.commit()

        raise HTTPException(
            status_code=400,
            detail="Attendance session has expired.",
        )

    # Security: normalize the submitted code before comparison.
    submitted_code = session_code.strip()

    if not submitted_code:
        raise HTTPException(
            status_code=400,
            detail="Attendance code is required.",
        )

    if submitted_code != session.session_code:
        raise HTTPException(
            status_code=400,
            detail="Invalid attendance code.",
        )

    # Security: validate the browser device session ID.
    device_session_value = device_session_id.strip()

    if not device_session_value:
        raise HTTPException(
            status_code=400,
            detail="Device session ID is required.",
        )

    if len(device_session_value) > 128:
        raise HTTPException(
            status_code=400,
            detail="Device session ID is too long.",
        )

    # Security: validate GPS coordinates when supplied.
    latitude_value = (
        location_latitude.strip()
        if location_latitude is not None
        else None
    )
    longitude_value = (
        location_longitude.strip()
        if location_longitude is not None
        else None
    )

    if (latitude_value is None) != (longitude_value is None):
        raise HTTPException(
            status_code=400,
            detail="Both latitude and longitude are required together.",
        )

    if latitude_value is not None and longitude_value is not None:
        try:
            latitude = float(latitude_value)
            longitude = float(longitude_value)
        except (TypeError, ValueError):
            raise HTTPException(
                status_code=400,
                detail="Invalid GPS coordinates.",
            )

        if not (-90 <= latitude <= 90):
            raise HTTPException(
                status_code=400,
                detail="Latitude must be between -90 and 90.",
            )

        if not (-180 <= longitude <= 180):
            raise HTTPException(
                status_code=400,
                detail="Longitude must be between -180 and 180.",
            )

    # Security: resolve the student from the authenticated user.
    # The client is not allowed to choose another student's database ID.
    student = db.query(Student).filter(
        Student.user_id == current_user.id,
        Student.college_id == session.college_id,
        Student.section_id == session.section_id,
        Student.is_active.is_(True),
    ).first()

    if not student:
        raise HTTPException(
            status_code=403,
            detail="Student is not authorized for this attendance session.",
        )

    existing = db.query(AttendanceRecord).filter(
        AttendanceRecord.session_id == session_id,
        AttendanceRecord.student_id == student.id,
    ).first()

    if existing:
        raise HTTPException(
            status_code=409,
            detail="Attendance has already been marked for this student.",
        )

    # Security: prevent one browser/device session from being
    # reused by a different student during the same attendance session.
    device_used_by_other_student = db.query(AttendanceRecord).filter(
        AttendanceRecord.session_id == session_id,
        AttendanceRecord.device_session_id == device_session_value,
        AttendanceRecord.student_id != student.id,
    ).first()

    if device_used_by_other_student:
        raise HTTPException(
            status_code=409,
            detail="This device session has already been used by another student for this attendance session.",
        )

    # Security: allow only supported image MIME types.
    allowed_content_types = {
        "image/jpeg": ".jpg",
        "image/png": ".png",
        "image/webp": ".webp",
    }

    content_type = (photo.content_type or "").lower().strip()

    if content_type not in allowed_content_types:
        raise HTTPException(
            status_code=400,
            detail="Only JPEG, PNG, and WebP images are allowed.",
        )

    # Security: reject suspicious or excessively long filenames.
    original_filename = Path(photo.filename or "").name

    if len(original_filename) > 255:
        raise HTTPException(
            status_code=400,
            detail="Photo filename is too long.",
        )

    content = await photo.read()

    if not content:
        raise HTTPException(
            status_code=400,
            detail="Photo is empty.",
        )

    if len(content) > 5 * 1024 * 1024:
        raise HTTPException(
            status_code=400,
            detail="Photo size must be 5 MB or less.",
        )

    extension = Path(original_filename).suffix.lower()

    expected_extension = allowed_content_types[content_type]

    if extension == ".jpeg":
        extension = ".jpg"

    if extension != expected_extension:
        raise HTTPException(
            status_code=400,
            detail="Photo file extension does not match its image type.",
        )

    # Security: verify the actual binary image signature.
    valid_signature = False

    if content_type == "image/jpeg":
        valid_signature = content.startswith(b"\\xFF\\xD8\\xFF")

    elif content_type == "image/png":
        valid_signature = content.startswith(
            b"\\x89PNG\\r\\n\\x1a\\n"
        )

    elif content_type == "image/webp":
        valid_signature = (
            len(content) >= 12
            and content.startswith(b"RIFF")
            and content[8:12] == b"WEBP"
        )

    if not valid_signature:
        raise HTTPException(
            status_code=400,
            detail="Photo content does not match the declared image type.",
        )

    filename = (
        f"session_{session_id}_student_{student.id}_"
        f"{secrets.token_hex(8)}{extension}"
    )

    photo_path = STORAGE_DIR / filename

    try:
        # Save the validated image only inside the controlled attendance storage.
        photo_path.write_bytes(content)

        record = AttendanceRecord(
            college_id=session.college_id,
            session_id=session.id,
            student_id=student.id,
            status="present",
            marked_at=now,
            live_photo_path=str(photo_path.relative_to(PROJECT_ROOT)),
            location_latitude=latitude_value,
            location_longitude=longitude_value,
            device_session_id=device_session_value,
            verification_method=(
                "code_photo_location"
                if latitude_value is not None and longitude_value is not None
                else "code_photo"
            ),
        )

        db.add(record)
        db.commit()
        db.refresh(record)

    except Exception:
        db.rollback()

        # Remove the photo if the database operation fails.
        if photo_path.exists():
            try:
                photo_path.unlink()
            except OSError:
                pass

        raise HTTPException(
            status_code=500,
            detail="Unable to save attendance record.",
        )

    return {
        "message": "Attendance marked successfully.",
        "attendance_id": record.id,
        "session_id": record.session_id,
        "student_id": record.student_id,
        "status": record.status,
        "marked_at": record.marked_at,
        "verification_method": record.verification_method,
    }


@router.get("/records/{record_id}/photo")
def get_attendance_photo(
    record_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    record = db.query(AttendanceRecord).filter(
        AttendanceRecord.id == record_id,
        AttendanceRecord.college_id == current_user.college_id,
    ).first()

    if not record:
        raise HTTPException(
            status_code=404,
            detail="Attendance record not found.",
        )

    # Students may access only their own attendance evidence.
    if current_user.role == "student":
        student = db.query(Student).filter(
            Student.user_id == current_user.id,
            Student.college_id == current_user.college_id,
            Student.is_active.is_(True),
        ).first()

        if not student or record.student_id != student.id:
            raise HTTPException(
                status_code=403,
                detail="You are not authorized to access this photo.",
            )

    # Teachers/admins must remain inside their own college.
    elif current_user.role not in {
        "teacher",
        "college_admin",
        "super_admin",
    }:
        raise HTTPException(
            status_code=403,
            detail="You are not authorized to access this photo.",
        )

    if current_user.role == "teacher":
        owns_session = db.query(AttendanceSession).join(
            Teacher, Teacher.id == AttendanceSession.teacher_id
        ).filter(
            AttendanceSession.id == record.session_id,
            Teacher.user_id == current_user.id,
            Teacher.college_id == current_user.college_id,
        ).first()
        if not owns_session:
            raise HTTPException(
                status_code=403,
                detail="Teachers can access evidence only for their own sessions.",
            )

    if not record.live_photo_path:
        raise HTTPException(
            status_code=404,
            detail="Attendance photo not available.",
        )

    project_root = PROJECT_ROOT.resolve()
    photo_path = (PROJECT_ROOT / record.live_photo_path).resolve()

    # Prevent path traversal outside the controlled project storage.
    try:
        photo_path.relative_to(project_root)
    except ValueError:
        raise HTTPException(
            status_code=403,
            detail="Invalid photo storage path.",
        )

    attendance_storage = STORAGE_DIR.resolve()

    try:
        photo_path.relative_to(attendance_storage)
    except ValueError:
        raise HTTPException(
            status_code=403,
            detail="Photo is outside the attendance storage.",
        )

    if not photo_path.is_file():
        raise HTTPException(
            status_code=404,
            detail="Attendance photo file not found.",
        )

    media_type = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".webp": "image/webp",
    }.get(photo_path.suffix.lower())

    if not media_type:
        raise HTTPException(
            status_code=400,
            detail="Unsupported attendance photo type.",
        )

    return Response(
        content=photo_path.read_bytes(),
        media_type=media_type,
        headers={
            "Cache-Control": "private, no-store",
        },
    )


@router.get("/sessions/{session_id}")
def get_attendance_session(
    session_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    session = db.query(AttendanceSession).filter(
        AttendanceSession.id == session_id,
        AttendanceSession.college_id == current_user.college_id,
    ).first()

    if not session:
        raise HTTPException(
            status_code=404,
            detail="Attendance session not found.",
        )

    if current_user.role == "teacher":
        owns_session = db.query(Teacher).filter(
            Teacher.id == session.teacher_id,
            Teacher.user_id == current_user.id,
            Teacher.college_id == current_user.college_id,
        ).first()
        if not owns_session:
            raise HTTPException(
                status_code=403,
                detail="Teachers can access only their own attendance sessions.",
            )

    if current_user.role == "student":
        student = db.query(Student).filter(
            Student.user_id == current_user.id,
            Student.college_id == current_user.college_id,
            Student.section_id == session.section_id,
            Student.is_active.is_(True),
        ).first()
        if not student:
            raise HTTPException(
                status_code=403,
                detail="Students can access only sessions for their own section.",
            )

    return {
        "id": session.id,
        "section_id": session.section_id,
        "subject_id": session.subject_id,
        "teacher_id": session.teacher_id,
        "session_code": (
            session.session_code
            if current_user.role in {
                "teacher",
                "college_admin",
                "super_admin",
            }
            else None
        ),
        "started_at": session.started_at,
        "expires_at": session.expires_at,
        "closed_at": session.closed_at,
        "is_active": session.is_active,
    }

