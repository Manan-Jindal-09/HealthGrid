"""Profile management for the signed-in user."""

from sqlalchemy.orm import Session

from app.database.models import User
from app.modules.users.schemas import ProfileUpdateRequest


def update_profile(db: Session, user: User, data: ProfileUpdateRequest) -> User:
    changes = data.model_dump(exclude_unset=True)  # only fields the client actually sent
    for field, value in changes.items():
        setattr(user, field, value)
    db.commit()
    db.refresh(user)
    return user
