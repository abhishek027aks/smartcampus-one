from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.routes.auth import get_current_user, require_roles
from app.core.database import get_db
from app.models import Notification


router = APIRouter(prefix="/notifications", tags=["Notifications"])


@router.get("")
def list_notifications(
    unread_only: bool = False,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    query = db.query(Notification).filter(
        Notification.college_id == current_user.college_id,
        Notification.user_id == current_user.id,
    )
    if unread_only:
        query = query.filter(Notification.is_read.is_(False))
    return [
        {
            "id": item.id,
            "title": item.title,
            "message": item.message,
            "type": item.notification_type,
            "is_read": item.is_read,
            "created_at": item.created_at,
        }
        for item in query.order_by(Notification.created_at.desc()).all()
    ]


@router.post("/{notification_id}/read")
def mark_notification_read(
    notification_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    item = db.query(Notification).filter(
        Notification.id == notification_id,
        Notification.college_id == current_user.college_id,
        Notification.user_id == current_user.id,
    ).first()
    if not item:
        raise HTTPException(status_code=404, detail="Notification not found.")
    item.is_read = True
    db.commit()
    return {"message": "Notification marked as read.", "notification_id": item.id}


@router.post("/broadcast")
def broadcast_notification(
    title: str,
    message: str,
    role: str | None = None,
    db: Session = Depends(get_db),
    current_user=Depends(require_roles("college_admin", "super_admin")),
):
    from app.models import User

    college_id = current_user.college_id
    if current_user.role == "super_admin":
        raise HTTPException(status_code=400, detail="Super administrators must target a college through its administrator account.")
    users = db.query(User).filter(User.college_id == college_id, User.is_active.is_(True))
    if role:
        users = users.filter(User.role == role)
    recipients = users.all()
    for recipient in recipients:
        db.add(Notification(college_id=college_id, user_id=recipient.id, title=title.strip(), message=message.strip(), notification_type="broadcast"))
    db.commit()
    return {"message": "Notification sent.", "recipient_count": len(recipients)}
