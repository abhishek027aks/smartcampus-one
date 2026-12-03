from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api.routes.auth import require_roles
from app.core.database import get_db
from app.api.routes.admin import flush_changes
from app.core.security import hash_password
from app.models import College, User
from app.services.audit import log_action


router = APIRouter(prefix="/platform", tags=["Platform Administration"])


class CollegeInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra='forbid')
    college_code: str = Field(min_length=2, max_length=20)
    name: str = Field(min_length=2, max_length=200)
    email: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=20)
    address: str | None = None
    timezone: str = Field(default="Asia/Kolkata", max_length=50)


def college_response(college: College) -> dict:
    return {
        "id": college.id,
        "college_code": college.college_code,
        "name": college.name,
        "email": college.email,
        "phone": college.phone,
        "address": college.address,
        "timezone": college.timezone,
        "is_active": college.is_active,
    }


@router.get("/colleges")
def list_colleges(db: Session = Depends(get_db), current_user=Depends(require_roles("super_admin"))):
    return [college_response(item) for item in db.query(College).order_by(College.name).all()]


@router.post("/colleges", status_code=201)
def create_college(payload: CollegeInput, db: Session = Depends(get_db), current_user=Depends(require_roles("super_admin"))):
    code = payload.college_code.strip().upper()
    if db.query(College).filter(College.college_code == code).first():
        raise HTTPException(status_code=409, detail="College code already exists.")
    if payload.email and db.query(College).filter(College.email == payload.email.strip().lower()).first():
        raise HTTPException(status_code=409, detail="College email already exists.")
    college = College(**payload.model_dump(exclude={"college_code", "email"}), college_code=code, email=payload.email.lower() if payload.email else None)
    db.add(college)
    flush_changes(db)
    log_action(db, college_id=college.id, actor_user_id=current_user.id, action="college.created", entity_type="college", entity_id=college.id)
    db.commit()
    return {"message": "College created.", "college": college_response(college)}


@router.get("/colleges/{college_id}")
def get_college(college_id: int, db: Session = Depends(get_db), current_user=Depends(require_roles("super_admin"))):
    college = db.query(College).filter(College.id == college_id).first()
    if not college:
        raise HTTPException(status_code=404, detail="College not found.")
    return college_response(college)


@router.put("/colleges/{college_id}")
def update_college(college_id: int, payload: CollegeInput, db: Session = Depends(get_db), current_user=Depends(require_roles("super_admin"))):
    college = db.query(College).filter(College.id == college_id).first()
    if not college:
        raise HTTPException(status_code=404, detail="College not found.")
    code = payload.college_code.strip().upper()
    duplicate = db.query(College).filter(College.college_code == code, College.id != college.id).first()
    if duplicate:
        raise HTTPException(status_code=409, detail="College code already exists.")
    for field, value in payload.model_dump().items():
        setattr(college, field, value.strip().lower() if field == "email" and value else value)
    college.college_code = code
    flush_changes(db)
    log_action(db, college_id=college.id, actor_user_id=current_user.id, action="college.updated", entity_type="college", entity_id=college.id)
    db.commit()
    return {"message": "College updated.", "college": college_response(college)}


@router.post("/colleges/{college_id}/status")
def set_college_status(college_id: int, is_active: bool, db: Session = Depends(get_db), current_user=Depends(require_roles("super_admin"))):
    college = db.query(College).filter(College.id == college_id).first()
    if not college:
        raise HTTPException(status_code=404, detail="College not found.")
    college.is_active = is_active
    flush_changes(db)
    log_action(db, college_id=college.id, actor_user_id=current_user.id, action="college.status_updated", entity_type="college", entity_id=college.id, details=f"is_active={is_active}")
    db.commit()
    return {"message": "College status updated.", "college": college_response(college)}


class CollegeAdminInput(BaseModel):
    full_name: str = Field(min_length=2, max_length=150)
    email: str = Field(min_length=5, max_length=255, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=8, max_length=72)


@router.post("/colleges/{college_id}/admins", status_code=201)
def provision_college_admin(
    college_id: int,
    payload: CollegeAdminInput,
    db: Session = Depends(get_db),
    current_user=Depends(require_roles("super_admin")),
):
    college = db.get(College, college_id)
    if not college or not college.is_active:
        raise HTTPException(status_code=404, detail="Active college not found.")
    user = User(
        college_id=college.id,
        full_name=payload.full_name.strip(),
        email=payload.email.lower(),
        password_hash=hash_password(payload.password),
        role="college_admin",
    )
    db.add(user)
    flush_changes(db)
    log_action(db, college_id=college.id, actor_user_id=current_user.id,
               action="user.created", entity_type="user", entity_id=user.id, details="role=college_admin")
    db.commit()
    return {"id": user.id, "message": "College administrator created."}
