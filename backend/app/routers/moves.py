"""Money to move between the user's own accounts (REQ-LED-15)."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import current_user
from app.models import Account, User
from app.money import to_pkr
from app.schemas import MoveOut
from app.services import moves

router = APIRouter(prefix="/moves", tags=["money"])


def _out(db: Session, m) -> MoveOut:
    names = {a.id: a.name for a in (db.get(Account, m.from_account_id), db.get(Account, m.to_account_id)) if a}
    return MoveOut(id=m.id, from_account_id=m.from_account_id, from_account=names.get(m.from_account_id, "?"),
                   to_account_id=m.to_account_id, to_account=names.get(m.to_account_id, "?"),
                   amount=to_pkr(m.amount), created_at=m.created_at)


@router.get("", response_model=list[MoveOut])
def list_moves(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return [_out(db, m) for m in moves.open_moves(db, user.id)]


@router.post("/{move_id}/done", response_model=MoveOut)
def done(move_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The user says they moved the money: trust it and record the transfer on both accounts."""
    return _out(db, moves.mark_done(db, user.id, move_id))
