from pydantic import BaseModel, EmailStr
from datetime import datetime
from typing import Optional, List

# Tenant Schemas
class TenantBase(BaseModel):
    name: str

class TenantCreate(TenantBase):
    pass

class TenantResponse(TenantBase):
    id: str
    created_at: datetime

    class Config:
        from_attributes = True

# User Schemas
class UserBase(BaseModel):
    email: EmailStr

class UserCreate(UserBase):
    password: str
    tenant_name: Optional[str] = None  # If provided, creates a new tenant
    tenant_id: Optional[str] = None    # If provided, joins existing tenant
    role: str = "member"

class UserLogin(BaseModel):
    email: EmailStr
    password: str

class UserResponse(UserBase):
    id: str
    tenant_id: str
    role: str
    created_at: datetime

    class Config:
        from_attributes = True

# Token Schemas
class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user: UserResponse

class TokenRefreshRequest(BaseModel):
    refresh_token: str

# Document Schemas
class DocumentResponse(BaseModel):
    id: str
    filename: str
    minio_key: str
    tenant_id: str
    status: str
    created_at: datetime

    class Config:
        from_attributes = True

# Chat Schemas
class ChatQuery(BaseModel):
    message: str

class Citation(BaseModel):
    document_id: str
    filename: str
    text_snippet: str

class ChatResponse(BaseModel):
    answer: str
    citations: List[Citation]
