"""Request models. Responses are hand-built camelCase dictionaries."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")


class LoginBody(StrictModel):
    password: str = ""


class DevicePatchBody(StrictModel):
    name: str | None = None
    ignored: bool | None = None


class MergeBody(StrictModel):
    source_id: str = Field(alias="sourceId")


class SplitBody(StrictModel):
    interface_id: str = Field(alias="interfaceId")
    name: str
    kind: str | None = None


class ForwardBody(StrictModel):
    device_id: str = Field(alias="deviceId")
    direction: str = "remote"
    bind_addr: str = Field(default="127.0.0.1", alias="bindAddr")
    bind_port: int = Field(alias="bindPort")
    target_host: str = Field(default="127.0.0.1", alias="targetHost")
    target_port: int = Field(alias="targetPort")
    protocol: str = "tcp"
    enabled: bool = True

    def payload(self) -> dict:
        return self.model_dump(by_alias=True)


class ListenerBody(StrictModel):
    action: str
    bind_addr: str = Field(default="127.0.0.1", alias="bindAddr")
    port: int
    ssh_user: str | None = Field(default=None, alias="sshUser")
    session_id: str | None = Field(default=None, alias="sessionId")
    source_ip: str | None = Field(default=None, alias="sourceIp")
    pid: int | None = None

    def payload(self) -> dict:
        return self.model_dump(by_alias=True)


class ClockBody(StrictModel):
    advance_seconds: int | None = Field(default=None, alias="advanceSeconds")
    reset: bool = False

    def payload(self) -> dict:
        return self.model_dump(by_alias=True)


class ScanBody(StrictModel):
    collector_id: str = Field(default="home", alias="collectorId")
    subnet: str | None = None
    hosts: list[dict] = Field(default_factory=list)
    scanned_at: str | None = Field(default=None, alias="scannedAt")

    def payload(self) -> dict:
        return self.model_dump(by_alias=True)
