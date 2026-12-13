"""Request models. Wire fields are camelCase."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="allow", populate_by_name=True)


class LoginRequest(BaseModel):
    password: str


class DevicePatch(StrictModel):
    name: str | None = None
    ignored: bool | None = None


class MergeRequest(StrictModel):
    sourceId: str


class SplitRequest(StrictModel):
    interfaceId: str
    name: str
    kind: str | None = None


class ForwardDeclaration(StrictModel):
    deviceId: str | None = None
    direction: str = "remote"
    bindAddr: str = "127.0.0.1"
    bindPort: int
    targetHost: str = "127.0.0.1"
    targetPort: int
    protocol: str = "tcp"
    enabled: bool = True


class ListenerInput(StrictModel):
    action: str = "attach"
    bindAddr: str = "127.0.0.1"
    port: int
    sshUser: str = "pedro"
    sessionId: str | None = None
    sourceIp: str | None = None
    pid: int | None = None


class ClockInput(StrictModel):
    advanceSeconds: int | None = None
    reset: bool = False


class HostObservation(StrictModel):
    ip: str
    mac: str | None = None
    vendor: str | None = None
    hostname: str | None = None
    networkType: str | None = None
    segment: str | None = None
    sources: list[str] = Field(default_factory=list)
    shelly: dict[str, Any] | None = None
    services: list[dict[str, Any]] = Field(default_factory=list)
    deviceId: str | None = None
    forwardId: str | None = None


class ScanPayload(StrictModel):
    collectorId: str | None = None
    subnet: str | None = None
    deviceId: str | None = None
    forwardId: str | None = None
    hosts: list[HostObservation] = Field(default_factory=list)


class AgentPayload(StrictModel):
    collectorId: str | None = None
    hostname: str | None = None
    os: str | None = None
    uptimeSeconds: int | None = None
    interfaces: list[dict[str, Any]] = Field(default_factory=list)
    services: list[dict[str, Any]] = Field(default_factory=list)
    deviceId: str | None = None
