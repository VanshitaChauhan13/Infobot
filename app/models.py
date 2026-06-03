from pydantic import BaseModel, EmailStr


class ChatCreateRequest(BaseModel):
    title: str


class ChatRenameRequest(BaseModel):
    title: str


class AskRequest(BaseModel):
    question: str


class SignupRequest(BaseModel):
    username: str
    email: str
    password: str


class LoginRequest(BaseModel):
    username: str  # can be username or email
    password: str