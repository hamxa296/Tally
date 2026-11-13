"""Approved categorisation rules (SRS 4.7)."""
from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import current_user
from app.models import Rule, User
from app.money import to_paisa, to_pkr
from app.schemas import ReorderIn, RuleIn, RuleOut, RulePatch
from app.services import ledger, rules
from app.services.ledger import NotFound

router = APIRouter(prefix="/rules", tags=["rules"])


def _out(r: Rule, sorted_now: int = 0) -> RuleOut:
    return RuleOut(
        id=r.id, priority=r.priority, enabled=r.enabled, counterparty_text=r.counterparty_text,
        counterparty_id=r.counterparty_id, account_id=r.account_id, source=r.source, direction=r.direction,
        min_amount=to_pkr(r.min_amount) if r.min_amount is not None else None,
        max_amount=to_pkr(r.max_amount) if r.max_amount is not None else None,
        intent=r.intent, pot_id=r.pot_id, times_applied=r.times_applied, sorted_now=sorted_now,
    )


def _owned(db: Session, user: User, rule_id: int) -> Rule:
    r = db.get(Rule, rule_id)
    if r is None or r.user_id != user.id:
        raise NotFound("Rule not found")
    return r


def _clean(text: str | None) -> str | None:
    text = (text or "").strip()
    return text or None


@router.get("", response_model=list[RuleOut])
def list_rules(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return [_out(r) for r in rules.ordered(db, user.id)]


@router.post("", response_model=RuleOut, status_code=201)
def create_rule(body: RuleIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Save as rule (REQ-RUL-01). With apply_now, matching transactions already in Review are sorted too."""
    r = Rule(
        user_id=user.id, priority=rules.next_priority(db, user.id), enabled=body.enabled,
        counterparty_text=_clean(body.counterparty_text), counterparty_id=body.counterparty_id,
        account_id=body.account_id, source=_clean(body.source), direction=body.direction,
        min_amount=to_paisa(body.min_amount) if body.min_amount else None,
        max_amount=to_paisa(body.max_amount) if body.max_amount else None,
        intent=body.intent, pot_id=body.pot_id,
    )
    rules.validate(db, user.id, r)
    with ledger.atomic(db):
        db.add(r)
    sorted_now = rules.run_pending(db, user.id) if body.apply_now and r.enabled else 0
    db.refresh(r)
    return _out(r, sorted_now)


@router.patch("/{rule_id}", response_model=RuleOut)
def update_rule(rule_id: int, body: RulePatch, user: User = Depends(current_user), db: Session = Depends(get_db)):
    r = _owned(db, user, rule_id)
    data = body.model_dump(exclude_unset=True)
    for k, v in data.items():
        if k in ("min_amount", "max_amount"):
            v = to_paisa(v) if v else None
        elif k in ("counterparty_text", "source"):
            v = _clean(v)
        elif k == "enabled" and v is None:
            continue
        setattr(r, k, v)
    try:
        rules.validate(db, user.id, r)
    except Exception:
        db.rollback()
        raise
    db.commit()
    return _out(r)


@router.delete("/{rule_id}", status_code=204)
def delete_rule(rule_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Already-sorted transactions stay where they are; they just no longer show the rule."""
    rules.delete(db, user.id, rule_id)
    return Response(status_code=204)


@router.post("/reorder", response_model=list[RuleOut])
def reorder(body: ReorderIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    rules.reorder(db, user.id, body.ids)
    return [_out(r) for r in rules.ordered(db, user.id)]


@router.post("/run")
def run(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Apply all rules to everything waiting in Review."""
    return {"sorted": rules.run_pending(db, user.id)}
