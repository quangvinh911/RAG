from datetime import timedelta
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from jose import jwt, JWTError

from app.api import deps
from app.core import security
from app.core.config import settings
from app.db.base import User, Tenant
from app.schemas import UserCreate, UserLogin, TokenResponse, TokenRefreshRequest, UserResponse

router = APIRouter()

@router.post("/register", response_model=TokenResponse)
def register(user_in: UserCreate, db: Session = Depends(deps.get_db)):
    # Check if user already exists
    user_exists = db.query(User).filter(User.email == user_in.email).first()
    if user_exists:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A user with this email already exists."
        )

    # Establish or join a tenant
    if user_in.tenant_name:
        # Create a new tenant
        tenant = Tenant(name=user_in.tenant_name)
        db.add(tenant)
        db.commit()
        db.refresh(tenant)
        tenant_id = tenant.id
    elif user_in.tenant_id:
        # Join existing tenant
        tenant = db.query(Tenant).filter(Tenant.id == user_in.tenant_id).first()
        if not tenant:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="The specified Tenant ID does not exist."
            )
        tenant_id = tenant.id
    else:
        # Generate default workspace
        tenant = Tenant(name=f"{user_in.email.split('@')[0]}'s Workspace")
        db.add(tenant)
        db.commit()
        db.refresh(tenant)
        tenant_id = tenant.id

    # Create user
    db_user = User(
        email=user_in.email,
        hashed_password=security.get_password_hash(user_in.password),
        tenant_id=tenant_id,
        role=user_in.role
    )
    db.add(db_user)
    db.commit()
    db.refresh(db_user)

    # Generate tokens
    access_token = security.create_access_token(
        subject=db_user.id,
        tenant_id=db_user.tenant_id,
        role=db_user.role
    )
    refresh_token = security.create_refresh_token(subject=db_user.id)

    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        user=UserResponse.from_orm(db_user)
    )

@router.post("/login", response_model=TokenResponse)
def login(login_in: UserLogin, db: Session = Depends(deps.get_db)):
    user = db.query(User).filter(User.email == login_in.email).first()
    if not user or not security.verify_password(login_in.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password."
        )

    access_token = security.create_access_token(
        subject=user.id,
        tenant_id=user.tenant_id,
        role=user.role
    )
    refresh_token = security.create_refresh_token(subject=user.id)

    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        user=UserResponse.from_orm(user)
    )

@router.post("/refresh", response_model=TokenResponse)
def refresh_token(refresh_in: TokenRefreshRequest, db: Session = Depends(deps.get_db)):
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid refresh token",
    )
    try:
        payload = jwt.decode(
            refresh_in.refresh_token, 
            settings.SECRET_KEY, 
            algorithms=[settings.ALGORITHM]
        )
        user_id: str = payload.get("sub")
        token_type: str = payload.get("type")
        if user_id is None or token_type != "refresh":
            raise credentials_exception
    except JWTError:
        raise credentials_exception

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise credentials_exception

    access_token = security.create_access_token(
        subject=user.id,
        tenant_id=user.tenant_id,
        role=user.role
    )
    new_refresh_token = security.create_refresh_token(subject=user.id)

    return TokenResponse(
        access_token=access_token,
        refresh_token=new_refresh_token,
        user=UserResponse.from_orm(user)
    )
