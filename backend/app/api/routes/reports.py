from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.routes.auth import get_current_user, require_roles
from app.core.database import get_db
from app.models import AttendanceRecord, AttendanceSession, Student, Subject, Teacher, TeacherSection, Timetable


router = APIRouter(prefix="/reports", tags=["Reports"])


def student_report(db: Session, student: Student) -> dict:
    sessions = (
        db.query(AttendanceSession.subject_id, func.count(AttendanceSession.id).label("total"))
        .filter(AttendanceSession.college_id == student.college_id, AttendanceSession.section_id == student.section_id)
        .group_by(AttendanceSession.subject_id)
        .subquery()
    )
    present = (
        db.query(AttendanceRecord.session_id, AttendanceRecord.student_id, AttendanceSession.subject_id)
        .join(AttendanceSession, AttendanceSession.id == AttendanceRecord.session_id)
        .filter(AttendanceRecord.student_id == student.id,
                AttendanceRecord.college_id == student.college_id,
                AttendanceSession.college_id == student.college_id,
                AttendanceSession.section_id == student.section_id,
                AttendanceRecord.status == "present")
        .subquery()
    )
    rows = (
        db.query(Subject.id, Subject.code, Subject.name, sessions.c.total, func.count(present.c.session_id).label("present"))
        .join(sessions, sessions.c.subject_id == Subject.id)
        .outerjoin(present, present.c.subject_id == Subject.id)
        .filter(Subject.college_id == student.college_id)
        .group_by(Subject.id, Subject.code, Subject.name, sessions.c.total)
        .order_by(Subject.code)
        .all()
    )
    subjects = []
    total_classes = 0
    total_present = 0
    for row in rows:
        total = int(row.total or 0)
        attended = int(row.present or 0)
        total_classes += total
        total_present += attended
        subjects.append({"subject_id": row.id, "code": row.code, "name": row.name, "total_classes": total, "present": attended, "absent": total - attended, "percentage": round((attended / total * 100) if total else 0, 2)})
    return {"student_id": student.id, "enrollment_number": student.enrollment_number, "total_classes": total_classes, "present": total_present, "absent": total_classes - total_present, "percentage": round((total_present / total_classes * 100) if total_classes else 0, 2), "subjects": subjects}


@router.get("/me/attendance")
def my_attendance_report(db: Session = Depends(get_db), current_user=Depends(require_roles("student"))):
    student = db.query(Student).filter(Student.user_id == current_user.id, Student.college_id == current_user.college_id, Student.is_active.is_(True)).first()
    if not student:
        raise HTTPException(status_code=404, detail="Student profile not found.")
    return student_report(db, student)


@router.get("/students/{student_id}/attendance")
def get_student_attendance_report(student_id: int, db: Session = Depends(get_db), current_user=Depends(require_roles("teacher", "college_admin", "super_admin"))):
    student = db.query(Student).filter(Student.id == student_id, Student.college_id == current_user.college_id, Student.is_active.is_(True)).first()
    if not student:
        raise HTTPException(status_code=404, detail="Student not found.")
    if current_user.role == "teacher":
        teacher = db.query(Teacher).filter(
            Teacher.user_id == current_user.id,
            Teacher.college_id == current_user.college_id,
            Teacher.is_active.is_(True),
        ).first()
        is_assigned_to_section = teacher and db.query(TeacherSection).filter(
            TeacherSection.teacher_id == teacher.id,
            TeacherSection.section_id == student.section_id,
        ).first()
        if not is_assigned_to_section:
            raise HTTPException(status_code=403, detail="Teacher is not assigned to this student's section.")
    return student_report(db, student)
