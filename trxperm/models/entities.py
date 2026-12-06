from typing import Literal

from pydantic import BaseModel, Field, field_validator

from trxperm.utils.addresses import normalize_address


class PermissionKey(BaseModel):
    address: str
    weight: int = Field(gt=0)

    _address = field_validator("address")(normalize_address)


class Permission(BaseModel):
    id: int = Field(ge=0)
    name: str = ""
    type: Literal["Owner", "Active", "Witness"]
    threshold: int = Field(gt=0)
    operations: str | None = None
    keys: list[PermissionKey]
    implicit: bool = False

    def weight(self, address: str) -> int:
        return sum(k.weight for k in self.keys if k.address == address)

    def can_sign_alone(self, address: str) -> bool:
        return self.weight(address) >= self.threshold


class PermissionUpdate(BaseModel):
    txid: str
    account: str
    block: int
    position: int
    timestamp: int
    permissions: list[Permission]
    previous: list[Permission] | None = None
    changes: list[dict] = Field(default_factory=list)


class Signature(BaseModel):
    txid: str
    signature_index: int
    account: str
    signer: str | None = None
    permission_id: int
    transaction_type: str
    timestamp: int
    block: int
    position: int
    verification: Literal["VERIFIED", "INVALID", "UNAVAILABLE"]
    authorization: str = "UNKNOWN"
    threshold_met: bool | None = None
    self_key: bool = False
    error: str | None = None


class Relationship(BaseModel):
    accounts: tuple[str, str]
    key: str
    type: Literal[
        "SHARED_OWNER",
        "SHARED_ACTIVE",
        "HISTORICAL_OWNER",
        "HISTORICAL_ACTIVE",
        "SHARED_SIGNER",
        "DIRECT_AUTHORITY",
    ]
    status: str
    temporal_relation: str = "UNKNOWN"
    evidence: list[dict] = Field(default_factory=list)


class AccountAnalysis(BaseModel):
    address: str
    status: Literal["AVAILABLE", "NOT_FOUND", "UNAVAILABLE"] = "AVAILABLE"
    permissions: list[Permission] = Field(default_factory=list)
    updates: list[PermissionUpdate] = Field(default_factory=list)
    signatures: list[Signature] = Field(default_factory=list)
    history_status: str = "NOT_QUERIED"
    warnings: list[str] = Field(default_factory=list)
    source: str = ""
    fetched_at: str = ""
