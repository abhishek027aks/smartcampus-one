from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.routes.auth import require_roles
from app.core.database import get_db
from app.core.security import hash_password
from app.models import AuditLog, Course, Department, Room, Section, Student, Subject, Teacher, TeacherSection, TeacherSubject, User
from app.services.audit import log_action


router = APIRouter(prefix="/admin", tags=["College Administration"])


class AdminInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra='forbid')


class DepartmentInput(AdminInput):
    name: str = Field(min_length=2, max_length=150)
    code: str = Field(min_length=2, max_length=30)


class CourseInput(DepartmentInput):
    department_id: int = Field(gt=0)
    duration_years: int = Field(default=3, ge=1, le=8)


class SectionInput(AdminInput):
    course_id: int = Field(gt=0)
    name: str = Field(min_length=1, max_length=50)
    semester: int = Field(ge=1, le=16)
    academic_year: str = Field(min_length=4, max_length=20)
    capacity: int = Field(default=60, ge=1, le=1000)


class SubjectInput(DepartmentInput):
    course_id: int = Field(gt=0)
    semester: int = Field(ge=1, le=16)
    credits: int = Field(default=3, ge=0, le=20)
    subject_type: str = Field(default="theory", pattern="^(theory|lab)$")


class RoomInput(AdminInput):
    room_number: str = Field(min_length=1, max_length=50)
    name: str | None = Field(default=None, max_length=100)
    room_type: str = Field(default="classroom", max_length=30)
    capacity: int = Field(default=60, ge=1, le=5000)
    building: str | None = Field(default=None, max_length=100)
    floor: int | None = None
    is_lab: bool = False


class UserInput(AdminInput):
    full_name: str = Field(min_length=2, max_length=150)
    email: str = Field(min_length=5, max_length=255, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=8, max_length=128)
    role: str = Field(pattern="^(teacher|student|college_admin)$")
    department_id: int | None = Field(default=None, gt=0)
    employee_id: str | None = Field(default=None, max_length=50)
    designation: str | None = Field(default=None, max_length=100)
    joining_date: date | None = None
    course_id: int | None = Field(default=None, gt=0)
    section_id: int | None = Field(default=None, gt=0)
    enrollment_number: str | None = Field(default=None, max_length=50)
    admission_year: int | None = Field(default=None, ge=2000, le=2100)
    current_semester: int | None = Field(default=None, ge=1, le=16)


class AssignmentInput(AdminInput):
    teacher_id: int = Field(gt=0)
    target_id: int = Field(gt=0)


RESOURCE_MODELS = {
    "departments": Department,
    "courses": Course,
    "sections": Section,
    "subjects": Subject,
    "rooms": Room,
}

RESOURCE_SCHEMAS = {
    "departments": DepartmentInput,
    "courses": CourseInput,
    "sections": SectionInput,
    "subjects": SubjectInput,
    "rooms": RoomInput,
}


def flush_changes(db: Session) -> None:
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Record conflicts with existing data.") from exc


def college_id_for(current_user) -> int:
    if current_user.role == "super_admin" or current_user.college_id is None:
        raise HTTPException(status_code=400, detail="Choose a college administrator account to manage a college.")
    return current_user.college_id


def active_for_college(db: Session, model, entity_id: int, college_id: int):
    item = db.query(model).filter(model.id == entity_id, model.college_id == college_id, model.is_active.is_(True)).first()
    if not item:
        raise HTTPException(status_code=400, detail=f"{model.__name__} is not active in this college.")
    return item


def created(db: Session, current_user, item, entity_type: str) -> dict:
    flush_changes(db)
    log_action(db, college_id=item.college_id, actor_user_id=current_user.id, action=f"{entity_type}.created", entity_type=entity_type, entity_id=item.id)
    db.commit()
    return {"message": f"{entity_type.replace('_', ' ').title()} created.", "id": item.id}


def record_for_college(db: Session, resource: str, entity_id: int, college_id: int):
    model = RESOURCE_MODELS.get(resource)
    if not model:
        raise HTTPException(status_code=404, detail="Unknown academic resource.")
    item = db.query(model).filter(model.id == entity_id, model.college_id == college_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Record not found.")
    return item


def record_response(item) -> dict[str, Any]:
    return {
        column.name: getattr(item, column.name)
        for column in item.__table__.columns
        if column.name not in {"created_at", "updated_at"}
    }


def validate_resource_references(db: Session, resource: str, values: dict, college_id: int) -> None:
    if resource == "courses" and "department_id" in values:
        active_for_college(db, Department, values["department_id"], college_id)
    if resource == "sections" and "course_id" in values:
        active_for_college(db, Course, values["course_id"], college_id)
    if resource == "subjects":
        course = active_for_college(db, Course, values["course_id"], college_id)
        active_for_college(db, Department, values["department_id"], college_id)
        if course.department_id != values["department_id"]:
            raise HTTPException(status_code=400, detail="Course does not belong to this department.")


@router.get("/catalog")
def catalog(db: Session = Depends(get_db), current_user=Depends(require_roles("college_admin"))):
    college_id = college_id_for(current_user)
    def rows(model):
        return [{column.name: getattr(item, column.name) for column in model.__table__.columns if column.name not in {"created_at", "updated_at"}} for item in db.query(model).filter(model.college_id == college_id, model.is_active.is_(True)).all()]
    return {"departments": rows(Department), "courses": rows(Course), "sections": rows(Section), "subjects": rows(Subject), "rooms": rows(Room), "teachers": rows(Teacher), "students": rows(Student)}


@router.post("/departments", status_code=201)
def create_department(payload: DepartmentInput, db: Session = Depends(get_db), current_user=Depends(require_roles("college_admin"))):
    college_id = college_id_for(current_user)
    duplicate = db.query(Department).filter(Department.college_id == college_id, Department.code == payload.code.upper()).first()
    if duplicate:
        raise HTTPException(status_code=409, detail="Department code already exists.")
    item = Department(college_id=college_id, name=payload.name.strip(), code=payload.code.strip().upper())
    db.add(item)
    return created(db, current_user, item, "department")


@router.post("/courses", status_code=201)
def create_course(payload: CourseInput, db: Session = Depends(get_db), current_user=Depends(require_roles("college_admin"))):
    college_id = college_id_for(current_user)
    active_for_college(db, Department, payload.department_id, college_id)
    item = Course(college_id=college_id, department_id=payload.department_id, name=payload.name.strip(), code=payload.code.strip().upper(), duration_years=payload.duration_years)
    db.add(item)
    return created(db, current_user, item, "course")


@router.post("/sections", status_code=201)
def create_section(payload: SectionInput, db: Session = Depends(get_db), current_user=Depends(require_roles("college_admin"))):
    college_id = college_id_for(current_user)
    active_for_college(db, Course, payload.course_id, college_id)
    item = Section(college_id=college_id, **payload.model_dump())
    db.add(item)
    return created(db, current_user, item, "section")


@router.post("/subjects", status_code=201)
def create_subject(payload: SubjectInput, db: Session = Depends(get_db), current_user=Depends(require_roles("college_admin"))):
    college_id = college_id_for(current_user)
    course = active_for_college(db, Course, payload.course_id, college_id)
    if course.department_id != payload.department_id:
        raise HTTPException(status_code=400, detail="Course does not belong to this department.")
    item = Subject(college_id=college_id, **payload.model_dump(exclude={"code"}), code=payload.code.upper())
    db.add(item)
    return created(db, current_user, item, "subject")


@router.post("/rooms", status_code=201)
def create_room(payload: RoomInput, db: Session = Depends(get_db), current_user=Depends(require_roles("college_admin"))):
    college_id = college_id_for(current_user)
    if db.query(Room).filter(Room.college_id == college_id, Room.room_number == payload.room_number.strip()).first():
        raise HTTPException(status_code=409, detail="Room number already exists.")
    item = Room(college_id=college_id, **payload.model_dump())
    db.add(item)
    return created(db, current_user, item, "room")


@router.post("/users", status_code=201)
def create_user(payload: UserInput, db: Session = Depends(get_db), current_user=Depends(require_roles("college_admin"))):
    college_id = college_id_for(current_user)
    if db.query(User).filter(User.email == str(payload.email)).first():
        raise HTTPException(status_code=409, detail="Email already exists.")
    user = User(college_id=college_id, full_name=payload.full_name.strip(), email=str(payload.email), password_hash=hash_password(payload.password), role=payload.role)
    db.add(user)
    flush_changes(db)
    if payload.role == "teacher":
        if not payload.department_id or not payload.employee_id:
            raise HTTPException(status_code=400, detail="Teacher requires department_id and employee_id.")
        active_for_college(db, Department, payload.department_id, college_id)
        db.add(Teacher(user_id=user.id, college_id=college_id, department_id=payload.department_id, employee_id=payload.employee_id, designation=payload.designation, joining_date=payload.joining_date))
    elif payload.role == "student":
        if not all([payload.course_id, payload.section_id, payload.enrollment_number, payload.admission_year, payload.current_semester]):
            raise HTTPException(status_code=400, detail="Student requires course, section, enrollment number, admission year, and semester.")
        active_for_college(db, Course, payload.course_id, college_id)
        section = active_for_college(db, Section, payload.section_id, college_id)
        if section.course_id != payload.course_id:
            raise HTTPException(status_code=400, detail="Section does not belong to the selected course.")
        db.add(Student(user_id=user.id, college_id=college_id, course_id=payload.course_id, section_id=payload.section_id, enrollment_number=payload.enrollment_number, admission_year=payload.admission_year, current_semester=payload.current_semester))
    log_action(db, college_id=college_id, actor_user_id=current_user.id, action="user.created", entity_type="user", entity_id=user.id, details=f"role={payload.role}")
    db.commit()
    return {"message": "User created.", "id": user.id, "role": user.role}


@router.get("/users/list")
def list_users(db: Session = Depends(get_db), current_user=Depends(require_roles("college_admin"))):
    college_id = college_id_for(current_user)
    return [{"id": user.id, "full_name": user.full_name, "email": user.email, "role": user.role, "is_active": user.is_active} for user in db.query(User).filter(User.college_id == college_id).order_by(User.id).all()]


@router.get("/audit")
def list_audit_events(
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user=Depends(require_roles("college_admin")),
):
    events = db.query(AuditLog).filter(AuditLog.college_id == college_id_for(current_user))
    return [
        {"id": item.id, "action": item.action, "entity_type": item.entity_type,
         "entity_id": item.entity_id, "actor_user_id": item.actor_user_id, "created_at": item.created_at}
        for item in events.order_by(AuditLog.id.desc()).limit(limit).all()
    ]


@router.post("/users/{user_id}/status")
def set_user_status(user_id: int, is_active: bool, db: Session = Depends(get_db), current_user=Depends(require_roles("college_admin"))):
    college_id = college_id_for(current_user)
    user = db.query(User).filter(User.id == user_id, User.college_id == college_id,
                                 User.role.in_(("teacher", "student", "college_admin"))).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    if user.id == current_user.id and not is_active:
        raise HTTPException(status_code=400, detail="You cannot deactivate your own account.")
    user.is_active = is_active
    log_action(db, college_id=college_id, actor_user_id=current_user.id,
               action="user.status_updated", entity_type="user", entity_id=user.id,
               details=f"is_active={is_active}")
    db.commit()
    return {"id": user.id, "is_active": user.is_active}


@router.get("/{resource}/{entity_id}")
def get_academic_record(resource: str, entity_id: int, db: Session = Depends(get_db), current_user=Depends(require_roles("college_admin"))):
    return record_response(record_for_college(db, resource, entity_id, college_id_for(current_user)))


@router.put("/{resource}/{entity_id}")
def update_academic_record(resource: str, entity_id: int, payload: dict[str, Any], db: Session = Depends(get_db), current_user=Depends(require_roles("college_admin"))):
    college_id = college_id_for(current_user)
    item = record_for_college(db, resource, entity_id, college_id)
    schema = RESOURCE_SCHEMAS[resource]
    if not payload or payload.keys() - schema.model_fields.keys():
        raise HTTPException(status_code=400, detail="Request contains unsupported or no update fields.")
    merged = {field: payload.get(field, getattr(item, field)) for field in schema.model_fields}
    try:
        values = schema.model_validate(merged).model_dump()
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors(include_context=False, include_input=False)) from exc
    validate_resource_references(db, resource, values, college_id)
    if "code" in values:
        values["code"] = values["code"].upper()
    for field in payload:
        setattr(item, field, values[field])
    flush_changes(db)
    log_action(db, college_id=college_id, actor_user_id=current_user.id, action=f"{resource}.updated", entity_type=resource, entity_id=item.id)
    db.commit()
    return {"message": "Record updated.", "record": record_response(item)}


@router.delete("/{resource}/{entity_id}")
def deactivate_academic_record(resource: str, entity_id: int, db: Session = Depends(get_db), current_user=Depends(require_roles("college_admin"))):
    college_id = college_id_for(current_user)
    item = record_for_college(db, resource, entity_id, college_id)
    if not item.is_active:
        return {"message": "Record is already inactive.", "id": item.id}
    item.is_active = False
    flush_changes(db)
    log_action(db, college_id=college_id, actor_user_id=current_user.id, action=f"{resource}.deactivated", entity_type=resource, entity_id=item.id)
    db.commit()
    return {"message": "Record deactivated.", "id": item.id}


@router.post("/teacher-subjects", status_code=201)
def assign_teacher_subject(payload: AssignmentInput, db: Session = Depends(get_db), current_user=Depends(require_roles("college_admin"))):
    college_id = college_id_for(current_user)
    teacher = active_for_college(db, Teacher, payload.teacher_id, college_id)
    subject = active_for_college(db, Subject, payload.target_id, college_id)
    if db.query(TeacherSubject).filter(TeacherSubject.teacher_id == teacher.id, TeacherSubject.subject_id == subject.id).first():
        raise HTTPException(status_code=409, detail="Teacher is already assigned to this subject.")
    item = TeacherSubject(teacher_id=teacher.id, subject_id=subject.id)
    db.add(item)
    flush_changes(db)
    log_action(db, college_id=college_id, actor_user_id=current_user.id, action="teacher_subject.assigned", entity_type="teacher_subject", entity_id=item.id)
    db.commit()
    return {"message": "Teacher subject assigned.", "id": item.id}


@router.post("/teacher-sections", status_code=201)
def assign_teacher_section(payload: AssignmentInput, db: Session = Depends(get_db), current_user=Depends(require_roles("college_admin"))):
    college_id = college_id_for(current_user)
    teacher = active_for_college(db, Teacher, payload.teacher_id, college_id)
    section = active_for_college(db, Section, payload.target_id, college_id)
    if db.query(TeacherSection).filter(TeacherSection.teacher_id == teacher.id, TeacherSection.section_id == section.id).first():
        raise HTTPException(status_code=409, detail="Teacher is already assigned to this section.")
    item = TeacherSection(teacher_id=teacher.id, section_id=section.id)
    db.add(item)
    flush_changes(db)
    log_action(db, college_id=college_id, actor_user_id=current_user.id, action="teacher_section.assigned", entity_type="teacher_section", entity_id=item.id)
    db.commit()
    return {"message": "Teacher section assigned.", "id": item.id}
