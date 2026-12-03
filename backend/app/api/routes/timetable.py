from datetime import time

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.api.routes.auth import get_current_user, require_roles
from app.models import College, Room, Student, Subject, Teacher, Timetable
from app.services.timetable_generator import GenerationInput, generate_schedule
from app.services.audit import log_action
from app.services.timetable_conflict import check_timetable_conflicts


router = APIRouter(prefix="/timetables", tags=["Timetable"])


class TimetableCreate(BaseModel):
    # Only super admins may choose a tenant explicitly. College admins are
    # always scoped to their own college by the server.
    college_id: int | None = Field(default=None, gt=0)
    section_id: int = Field(gt=0)
    subject_id: int = Field(gt=0)
    teacher_id: int = Field(gt=0)
    room_id: int = Field(gt=0)
    day_of_week: int = Field(ge=1, le=7)
    start_time: time
    end_time: time
    period_number: int = Field(gt=0)
    timetable_type: str = "regular"
    notes: str | None = None


class TimetableUpdate(BaseModel):
    section_id: int = Field(gt=0)
    subject_id: int = Field(gt=0)
    teacher_id: int = Field(gt=0)
    room_id: int = Field(gt=0)
    day_of_week: int = Field(ge=1, le=7)
    start_time: time
    end_time: time
    period_number: int = Field(gt=0)
    timetable_type: str = "regular"
    notes: str | None = None


def timetable_response(timetable: Timetable) -> dict:
    return {
        "id": timetable.id,
        "college_id": timetable.college_id,
        "section_id": timetable.section_id,
        "subject_id": timetable.subject_id,
        "teacher_id": timetable.teacher_id,
        "room_id": timetable.room_id,
        "day_of_week": timetable.day_of_week,
        "start_time": timetable.start_time.isoformat(),
        "end_time": timetable.end_time.isoformat(),
        "period_number": timetable.period_number,
        "timetable_type": timetable.timetable_type,
        "notes": timetable.notes,
        "is_active": timetable.is_active,
    }


def resolve_college_id(
    requested_college_id: int | None,
    current_user,
) -> int:
    if current_user.role == "super_admin":
        if requested_college_id is None:
            raise HTTPException(
                status_code=400,
                detail="college_id is required for super administrators.",
            )
        return requested_college_id

    if current_user.college_id is None:
        raise HTTPException(
            status_code=403,
            detail="This user is not assigned to a college.",
        )

    if (
        requested_college_id is not None
        and requested_college_id != current_user.college_id
    ):
        raise HTTPException(
            status_code=403,
            detail="You cannot manage another college's timetable.",
        )

    return current_user.college_id


def apply_reader_scope(query, db: Session, current_user):
    if current_user.role == "teacher":
        teacher = db.query(Teacher).filter(
            Teacher.user_id == current_user.id,
            Teacher.college_id == current_user.college_id,
            Teacher.is_active.is_(True),
        ).first()
        if not teacher:
            raise HTTPException(status_code=403, detail="Teacher profile not found.")
        return query.filter(Timetable.teacher_id == teacher.id)

    if current_user.role == "student":
        student = db.query(Student).filter(
            Student.user_id == current_user.id,
            Student.college_id == current_user.college_id,
            Student.is_active.is_(True),
        ).first()
        if not student:
            raise HTTPException(status_code=403, detail="Student profile not found.")
        return query.filter(Timetable.section_id == student.section_id)

    return query


@router.get("")
def list_timetables(
    college_id: int | None = None,
    section_id: int | None = None,
    teacher_id: int | None = None,
    day_of_week: int | None = Query(default=None, ge=1, le=7),
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    query = db.query(Timetable).filter(Timetable.is_active.is_(True))

    resolved_college_id = resolve_college_id(college_id, current_user)
    query = query.filter(Timetable.college_id == resolved_college_id)
    query = apply_reader_scope(query, db, current_user)
    if section_id is not None:
        query = query.filter(Timetable.section_id == section_id)
    if teacher_id is not None:
        query = query.filter(Timetable.teacher_id == teacher_id)
    if day_of_week is not None:
        query = query.filter(Timetable.day_of_week == day_of_week)

    entries = query.order_by(
        Timetable.day_of_week,
        Timetable.start_time,
        Timetable.period_number,
    ).all()

    if not entries:
        return []
    subjects = dict(db.query(Subject.id, Subject.name).filter(
        Subject.college_id == resolved_college_id, Subject.id.in_({item.subject_id for item in entries}),
    ).all())
    rooms = dict(db.query(Room.id, Room.room_number).filter(
        Room.college_id == resolved_college_id, Room.id.in_({item.room_id for item in entries}),
    ).all())
    return [
        dict(timetable_response(entry), subject_name=subjects.get(entry.subject_id), room_number=rooms.get(entry.room_id))
        for entry in entries
    ]


@router.get("/{timetable_id}")
def get_timetable(
    timetable_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    timetable = db.query(Timetable).filter(
        Timetable.id == timetable_id,
        Timetable.is_active.is_(True),
    ).first()

    if not timetable:
        raise HTTPException(status_code=404, detail="Timetable not found.")

    resolve_college_id(timetable.college_id, current_user)

    scoped = apply_reader_scope(
        db.query(Timetable).filter(Timetable.id == timetable.id),
        db,
        current_user,
    ).first()
    if not scoped:
        raise HTTPException(status_code=403, detail="You cannot access this timetable entry.")

    return timetable_response(timetable)


def lock_college_schedule(db: Session, college_id: int) -> None:
    college = db.query(College.id).filter(College.id == college_id).with_for_update().first()
    if not college:
        raise HTTPException(status_code=404, detail="College not found.")


@router.post("/generate", status_code=201)
def generate_timetable(
    payload: GenerationInput,
    db: Session = Depends(get_db),
    current_user=Depends(require_roles("college_admin")),
):
    college_id = resolve_college_id(None, current_user)
    lock_college_schedule(db, college_id)
    entries = generate_schedule(db, college_id, payload)
    if entries:
        log_action(db, college_id=college_id, actor_user_id=current_user.id,
                   action="timetable.generated", entity_type="section", entity_id=payload.section_id,
                   details=f"periods={len(entries)}")
    result = {"created": len(entries), "entries": [timetable_response(entry) for entry in entries]}
    db.commit()
    return result


@router.post("", status_code=201)
def create_timetable(
    payload: TimetableCreate,
    db: Session = Depends(get_db),
    current_user=Depends(require_roles("college_admin", "super_admin")),
):
    if payload.start_time >= payload.end_time:
        raise HTTPException(
            status_code=400,
            detail="Start time must be earlier than end time.",
        )

    college_id = resolve_college_id(payload.college_id, current_user)
    lock_college_schedule(db, college_id)

    conflicts = check_timetable_conflicts(
        db=db,
        college_id=college_id,
        section_id=payload.section_id,
        subject_id=payload.subject_id,
        teacher_id=payload.teacher_id,
        room_id=payload.room_id,
        day_of_week=payload.day_of_week,
        start_time=payload.start_time,
        end_time=payload.end_time,
    )

    if conflicts:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "Timetable conflicts detected.",
                "conflicts": conflicts,
            },
        )

    timetable = Timetable(
        college_id=college_id,
        section_id=payload.section_id,
        subject_id=payload.subject_id,
        teacher_id=payload.teacher_id,
        room_id=payload.room_id,
        day_of_week=payload.day_of_week,
        start_time=payload.start_time,
        end_time=payload.end_time,
        period_number=payload.period_number,
        timetable_type=payload.timetable_type,
        notes=payload.notes,
    )

    db.add(timetable)
    db.commit()
    db.refresh(timetable)

    return {
        "message": "Timetable created successfully.",
        "timetable": timetable_response(timetable),
    }


@router.put("/{timetable_id}")
def update_timetable(
    timetable_id: int,
    payload: TimetableUpdate,
    db: Session = Depends(get_db),
    current_user=Depends(require_roles("college_admin", "super_admin")),
):
    timetable = db.query(Timetable).filter(
        Timetable.id == timetable_id,
        Timetable.is_active.is_(True),
    ).first()

    if not timetable:
        raise HTTPException(status_code=404, detail="Timetable not found.")

    resolve_college_id(timetable.college_id, current_user)
    lock_college_schedule(db, timetable.college_id)
    db.refresh(timetable)
    if not timetable.is_active:
        raise HTTPException(status_code=404, detail="Timetable not found.")

    if payload.start_time >= payload.end_time:
        raise HTTPException(
            status_code=400,
            detail="Start time must be earlier than end time.",
        )

    conflicts = check_timetable_conflicts(
        db=db,
        college_id=timetable.college_id,
        section_id=payload.section_id,
        subject_id=payload.subject_id,
        teacher_id=payload.teacher_id,
        room_id=payload.room_id,
        day_of_week=payload.day_of_week,
        start_time=payload.start_time,
        end_time=payload.end_time,
        exclude_timetable_id=timetable_id,
    )

    if conflicts:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "Timetable conflicts detected.",
                "conflicts": conflicts,
            },
        )

    timetable.section_id = payload.section_id
    timetable.subject_id = payload.subject_id
    timetable.teacher_id = payload.teacher_id
    timetable.room_id = payload.room_id
    timetable.day_of_week = payload.day_of_week
    timetable.start_time = payload.start_time
    timetable.end_time = payload.end_time
    timetable.period_number = payload.period_number
    timetable.timetable_type = payload.timetable_type
    timetable.notes = payload.notes

    db.commit()
    db.refresh(timetable)

    return {
        "message": "Timetable updated successfully.",
        "timetable": timetable_response(timetable),
    }


@router.delete("/{timetable_id}")
def delete_timetable(
    timetable_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(require_roles("college_admin", "super_admin")),
):
    timetable = db.query(Timetable).filter(
        Timetable.id == timetable_id,
        Timetable.is_active.is_(True),
    ).first()

    if not timetable:
        raise HTTPException(status_code=404, detail="Timetable not found.")

    resolve_college_id(timetable.college_id, current_user)
    lock_college_schedule(db, timetable.college_id)
    db.refresh(timetable)
    if not timetable.is_active:
        raise HTTPException(status_code=404, detail="Timetable not found.")

    timetable.is_active = False
    db.commit()

    return {
        "message": "Timetable deleted successfully.",
        "timetable_id": timetable_id,
    }
