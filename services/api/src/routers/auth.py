import hmac
import secrets
from typing import Optional
from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from sqlalchemy.orm import Session
from ..config import settings
from ..database import get_db
from ..models.user import User
from ..models.workspace import Workspace
from ..models.document import Document
from ..services.auth_service import AuthService
from ..services.document_service import DocumentService
from .demo_corpus import DEMO_CORPUS_FILES
from ..schemas.api import UserRegisterRequest, UserLoginRequest, TokenResponse, UserResponse
from .deps import extract_bearer_or_cookie_token, get_current_user

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _set_auth_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=settings.ACCESS_COOKIE_NAME,
        value=token,
        httponly=True,
        secure=(settings.ENVIRONMENT.lower() == "production"),
        samesite="lax",
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        path="/",
    )


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(req: UserRegisterRequest, response: Response, db: Session = Depends(get_db)):
    if not settings.ALLOW_PUBLIC_REGISTRATION:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "REGISTRATION_DISABLED", "message": "Public registration is currently disabled."},
        )

    if settings.REGISTRATION_INVITE_CODE:
        provided = (req.invite_code or "").encode("utf-8")
        expected = settings.REGISTRATION_INVITE_CODE.encode("utf-8")
        if not hmac.compare_digest(provided, expected):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={"code": "INVALID_INVITE_CODE", "message": "Valid invite code required for registration."},
            )

    try:
        user = AuthService.register_user(db, req.email, req.password)
    except ValueError:
        # Generic error message prevents account email enumeration
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "REGISTRATION_FAILED", "message": "Unable to complete registration with those details."},
        )

    token = AuthService.create_access_token({"sub": user.id, "email": user.email})
    _set_auth_cookie(response, token)
    return TokenResponse(
        access_token=token,
        token_type="bearer",
        user_id=user.id,
        email=user.email,
    )


@router.post("/login", response_model=TokenResponse)
def login(req: UserLoginRequest, response: Response, db: Session = Depends(get_db)):
    user = AuthService.authenticate_user(db, req.email, req.password)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "INVALID_CREDENTIALS", "message": "Invalid email or password."},
        )

    token = AuthService.create_access_token({"sub": user.id, "email": user.email})
    _set_auth_cookie(response, token)
    return TokenResponse(
        access_token=token,
        token_type="bearer",
        user_id=user.id,
        email=user.email,
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    response: Response,
    authorization: Optional[str] = Header(None),
):
    token = extract_bearer_or_cookie_token(request, authorization)
    if token:
        AuthService.revoke_token(token)
    response.delete_cookie(
        key=settings.ACCESS_COOKIE_NAME,
        httponly=True,
        secure=(settings.ENVIRONMENT.lower() == "production"),
        samesite="lax",
        path="/",
    )
    return None


@router.get("/me", response_model=UserResponse)
def get_me(user: User = Depends(get_current_user)):
    return UserResponse(
        id=user.id,
        email=user.email,
        created_at=user.created_at,
    )


DEMO_EMAIL = "demo@researchpilot.example"
DEMO_WORKSPACE_NAME = "Distributed Systems Demo Lab"


@router.post("/demo")
def demo_login(response: Response, db: Session = Depends(get_db)):
    """
    Create or reuse a sandboxed demo session and idempotently seed 3 technical
    papers (Raft, LSM-Tree, HNSW) so reviewers can test grounded citations and
    honest abstention immediately with zero signup.
    """
    user = db.query(User).filter(User.email == DEMO_EMAIL).first()
    if not user:
        user = AuthService.register_user(db, DEMO_EMAIL, secrets.token_urlsafe(32))

    workspace = (
        db.query(Workspace)
        .filter(Workspace.owner_id == user.id, Workspace.name == DEMO_WORKSPACE_NAME)
        .first()
    )
    if not workspace:
        workspace = Workspace(owner_id=user.id, name=DEMO_WORKSPACE_NAME)
        db.add(workspace)
        db.commit()
        db.refresh(workspace)

    existing_filenames = {
        row.filename
        for row in db.query(Document)
        .filter(Document.workspace_id == workspace.id, Document.status.in_(["ready", "processing", "queued"]))
        .all()
    }

    seeded = 0
    for filename, text in DEMO_CORPUS_FILES:
        if filename in existing_filenames:
            continue
        DocumentService.upload_document(
            db=db,
            workspace_id=workspace.id,
            filename=filename,
            content=text.encode("utf-8"),
            mime_type="text/plain",
        )
        seeded += 1

    token = AuthService.create_access_token({"sub": user.id, "email": user.email})
    _set_auth_cookie(response, token)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user_id": user.id,
        "email": user.email,
        "workspace_id": workspace.id,
        "workspace_name": workspace.name,
        "seeded_documents": seeded,
    }
