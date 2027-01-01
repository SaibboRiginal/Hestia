from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator


class FetchHtmlRequest(BaseModel):
    url: str = Field(min_length=8)
    timeout_seconds: int = Field(default=30, ge=3, le=120)
    wait_ms: int = Field(default=3000, ge=0, le=20000)
    strategy: Literal["edge_cdp", "cdp"] = "edge_cdp"
    cdp_endpoint: Optional[str] = None
    # How many of the pictures the page declares as its own (product, article) come with it, as bytes.
    pictures: int = Field(default=0, ge=0, le=4)

    @field_validator("url")
    @classmethod
    def web_only(cls, url: str) -> str:
        """The page opens in a browser of the owner's computer: a file:// address would read their files."""
        url = url.strip()
        if not url.lower().startswith(("http://", "https://")):
            raise ValueError("only http and https addresses")
        return url


class FetchHtmlResponse(BaseModel):
    status: Literal["ok", "error"]
    fetch_method: Optional[str] = None
    url: str
    final_url: Optional[str] = None
    http_status: Optional[int] = None
    blocked: bool = False
    content_length: int = 0
    html: str = ""
    pictures: list[dict] = Field(default_factory=list)
    error: Optional[str] = None


class ReadPageRequest(BaseModel):
    url: str = Field(min_length=4, max_length=2000)
    timeout_seconds: int = Field(default=15, ge=5, le=25)
