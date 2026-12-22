from pydantic import BaseModel, EmailStr, Field, field_validator
from datetime import date
class Register(BaseModel):
    email: EmailStr; password: str=Field(min_length=8,max_length=72); name: str=Field(min_length=2,max_length=120); state: str|None=None; district: str|None=None; crops:list[str]=Field(default_factory=list)
    @field_validator('email')
    @classmethod
    def normalize_email(cls,value): return str(value).strip().casefold()
class Login(BaseModel):
    email: EmailStr; password:str
    @field_validator('email')
    @classmethod
    def normalize_email(cls,value): return str(value).strip().casefold()
class Profile(BaseModel): name:str=Field(min_length=2,max_length=120); state:str|None=None; district:str|None=None; crops:list[str]=Field(default_factory=list)
class PriceRequest(BaseModel):
    commodity:str=Field(min_length=1,max_length=120); state:str=Field(min_length=1,max_length=100); district:str|None=None; market:str|None=None; variety:str|None=None; prediction_date:str
    @field_validator('prediction_date')
    @classmethod
    def valid_prediction_date(cls,value):
        try: date.fromisoformat(value)
        except (TypeError,ValueError) as exc: raise ValueError('prediction_date must use YYYY-MM-DD format.') from exc
        return value
class PostInput(BaseModel): title:str=Field(min_length=3,max_length=180); body:str=Field(min_length=5,max_length=5000); category:str=Field(pattern='^(help|experience|discussion|requirement)$')
class CommentInput(BaseModel): body:str=Field(min_length=1,max_length=2000)
