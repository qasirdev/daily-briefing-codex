"""The owner's answer to a suggested action (spec 013)."""

import uuid
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response

from backend.app.features.approvals.actions import Actions, Refused
from backend.app.features.web.auth import changes

router = APIRouter(prefix="/api/proposals", dependencies=changes)


@router.post("/{proposal_id}/{answer}", status_code=204)
async def decide(
    request: Request, proposal_id: uuid.UUID, answer: Literal["approve", "reject", "undo"]
) -> Response:
    actions = Actions(request.app.state.sessions, request.app.state.settings.briefing_tz)
    act = {"approve": actions.approve, "reject": actions.reject, "undo": actions.undo}[answer]
    try:
        await act(proposal_id)
    except Refused as refused:
        status = 404 if refused.code == "not_found" else 409
        raise HTTPException(status, refused.code) from None
    return Response(status_code=204)
