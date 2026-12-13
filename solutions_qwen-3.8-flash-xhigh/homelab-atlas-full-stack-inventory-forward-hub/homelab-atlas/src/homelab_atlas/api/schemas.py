"""Pydantic request bodies (camelCase on the wire)."""

from __future__ import annotations

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    password: str


class DevicePatch(BaseModel):
    name: str | None = None
    ignored: bool | None = None


class MergeRequest(BaseModel):
    sourceId: str


class SplitRequest(BaseModel):
    interfaceId: str
    name: str
    kind: str | None = None


class ForwardDeclaration(BaseModel):
    deviceId: str
    direction: str = "remote"
    bindAddr: str = "127.0.0.1"
    bindPort: int
    targetHost: str = "127.0.0.1"
    targetPort: int
    protocol: str = "tcp"
    enabled: bool = True


class ListenerRequest(BaseModel):
    action: str
    bindAddr: str = "127.0.0.1"
    port: int
    sshUser: str | None = None
    sessionId: str | None = None
    sourceIp: str | None = None
    pid: int | None = None


class ClockRequest(BaseModel):
    advanceSeconds: int | None = None
    reset: bool = False


class AgentHeartbeat(BaseModel):
    hostname: str | None = None
    os: str | None = None
    uptimeSeconds: int | None = None
    interfaces: list[dict] = Field(default_factory=list)
    services: list[dict] = Field(default_factory=list)


class ScanBody(BaseModel):
    collectorId: str = "home"
    subnet: str = "192.168.1.0/24"
    hosts: list[dict] = Field(default_factory=list)
