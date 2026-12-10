import datetime
import threading
import time
import uuid
from typing import Optional, Dict, Any
import jwt
import bcrypt
from sqlalchemy.orm import Session
from ..models.user import User
from ..models.workspace import Workspace
from ..config import settings

# Thread-safe in-process JWT revocation table keyed by `jti` -> expiration epoch
_REVOKED_JTIS: Dict[str, float] = {}
_REVOKED_LOCK = threading.Lock()


class AuthService:
    @staticmethod
    def hash_password(password: str) -> str:
        salt = bcrypt.gensalt()
        return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")

    @staticmethod
    def verify_password(plain_password: str, hashed_password: str) -> bool:
        try:
            raw_bytes = plain_password.encode("utf-8")
            if len(raw_bytes) > 72:
                return False
            return bcrypt.checkpw(raw_bytes, hashed_password.encode("utf-8"))
        except ValueError:
            return False

    @staticmethod
    def create_access_token(data: Dict[str, Any], expires_delta: Optional[datetime.timedelta] = None) -> str:
        to_encode = data.copy()
        now = datetime.datetime.now(datetime.timezone.utc)
        if expires_delta:
            expire = now + expires_delta
        else:
            expire = now + datetime.timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
        to_encode.update({"exp": expire, "iat": now, "jti": str(uuid.uuid4())})
        encoded_jwt = jwt.encode(to_encode, settings.AUTH_SECRET, algorithm="HS256")
        return encoded_jwt

    @classmethod
    def revoke_token(cls, token: str) -> None:
        """Records the JWT `jti` in the revocation store until its natural expiration."""
        try:
            payload = jwt.decode(token, settings.AUTH_SECRET, algorithms=["HS256"])
        except jwt.PyJWTError:
            return
        jti = payload.get("jti")
        exp = float(payload.get("exp") or (time.time() + 3600))
        if not jti:
            return
        now = time.time()
        with _REVOKED_LOCK:
            for k in [k for k, v in _REVOKED_JTIS.items() if v < now]:
                del _REVOKED_JTIS[k]
            _REVOKED_JTIS[str(jti)] = exp

    @staticmethod
    def decode_token(token: str) -> Optional[Dict[str, Any]]:
        try:
            payload = jwt.decode(token, settings.AUTH_SECRET, algorithms=["HS256"])
        except jwt.PyJWTError:
            return None
        jti = payload.get("jti")
        if jti:
            with _REVOKED_LOCK:
                if str(jti) in _REVOKED_JTIS:
                    return None
        return payload

    @classmethod
    def register_user(cls, db: Session, email: str, password: str) -> User:
        existing = db.query(User).filter(User.email == email.lower().strip()).first()
        if existing:
            raise ValueError(f"User with email '{email}' already exists.")

        user = User(
            email=email.lower().strip(),
            hashed_password=cls.hash_password(password),
            auth_subject=email.lower().strip(),
        )
        db.add(user)
        db.commit()
        db.refresh(user)

        # Create a default personal workspace for every new user
        default_ws = Workspace(
            owner_id=user.id,
            name="Default Workspace",
        )
        db.add(default_ws)
        db.commit()

        return user

    @classmethod
    def authenticate_user(cls, db: Session, email: str, password: str) -> Optional[User]:
        user = db.query(User).filter(User.email == email.lower().strip()).first()
        if not user:
            return None
        if not cls.verify_password(password, user.hashed_password):
            return None
        return user
