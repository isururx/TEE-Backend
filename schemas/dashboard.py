from typing import Optional

from pydantic import BaseModel


class SupplierCreate(BaseModel):
    name: str
    category: Optional[str] = "General Supplies"
    contact: Optional[str] = "N/A"
    email: Optional[str] = ""
