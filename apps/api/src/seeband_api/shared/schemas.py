"""Response models that more than one domain returns."""

from pydantic import BaseModel


class BoundsResponse(BaseModel):
    lower: float
    upper: float
