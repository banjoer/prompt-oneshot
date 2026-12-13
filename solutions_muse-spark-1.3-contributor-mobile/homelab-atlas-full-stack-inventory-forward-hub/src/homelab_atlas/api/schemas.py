"""Request models and their strict, problem-friendly validation."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

DeviceKind = Literal["phone", "printer", "laptop", "server", "vps", "shelly", "iot", "other", "unknown"]


class LoginRequest(BaseModel):
    username: str = "admin"
    password: str = Field(min_length=1, max_length=512)


class DevicePatch(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    ignored: bool | None = None

    @field_validator("name")
    @classmethod
    def _name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("name must not be empty")
        return value

    @model_validator(mode="after")
    def _one(self) -> "DevicePatch":
        if self.name is None and self.ignored is None:
            raise ValueError("provide name and/or ignored")
        return self


class MergeRequest(BaseModel):
    sourceId: str = Field(min_length=1, max_length=64)


class SplitRequest(BaseModel):
    interfaceId: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=120)
    kind: DeviceKind | None = None

    @field_validator("name")
    @classmethod
    def _strip(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("name must not be empty")
        return value


class ForwardDeclaration(BaseModel):
    deviceId: str = Field(min_length=1, max_length=64)
    direction: Literal["remote", "local"] = "remote"
    bindAddr: str = "127.0.0.1"
    bindPort: int = Field(ge=20000, le=29999)
    targetHost: str = Field(default="127.0.0.1", min_length=1, max_length=255)
    targetPort: int = Field(ge=1, le=65535)
    protocol: Literal["tcp", "http"] = "tcp"
    enabled: bool = True

    @field_validator("bindAddr")
    @classmethod
    def _loopback(cls, value: str) -> str:
        if value != "127.0.0.1":
            raise ValueError("bindAddr must be 127.0.0.1")
        return value

    @field_validator("targetHost")
    @classmethod
    def _target(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("targetHost must not be empty")
        return value


class ListenerRequest(BaseModel):
    action: Literal["attach", "detach"]
    bindAddr: str = "127.0.0.1"
    port: int = Field(ge=1, le=65535)
    sshUser: str | None = Field(default=None, max_length=64)
    sessionId: str | None = Field(default=None, max_length=64)
    sourceIp: str | None = Field(default=None, max_length=64)
    pid: int | None = Field(default=None, ge=1)

    @field_validator("bindAddr")
    @classmethod
    def _bind(cls, value: str) -> str:
        if value != "127.0.0.1":
            raise ValueError("bindAddr must be 127.0.0.1")
        return value


class ClockRequest(BaseModel):
    advanceSeconds: int | None = Field(default=None, ge=0, le=7 * 24 * 3600)
    reset: bool = False

    @model_validator(mode="after")
    def _one(self) -> "ClockRequest":
        if not self.reset and not self.advanceSeconds:
            raise ValueError("advanceSeconds or reset is required")
        return self


class ScanHost(BaseModel):
    ip: str = Field(min_length=1, max_length=64)
    mac: str | None = None
    vendor: str | None = None
    sources: list[str] = Field(default_factory=list)
    shelly: dict | None = None


class ScanPayload(BaseModel):
    collectorId: str | None = None
    subnet: str | None = None
    hosts: list[ScanHost] = Field(default_factory=list)


class AgentInterface(BaseModel):
    name: str | None = None
    ip: str = Field(min_length=1, max_length=64)
    mac: str | None = None
    networkType: str | None = None
    segment: str | None = None


class AgentService(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    localHost: str = "127.0.0.1"
    localPort: int = Field(ge=1, le=65535)
    protocol: str = "tcp"
    healthPath: str | None = None


class AgentPayload(BaseModel):
    hostname: str | None = None
    os: str | None = None
    uptimeSeconds: int | None = None
    interfaces: list[AgentInterface] = Field(default_factory=list)
    services: list[AgentService] = Field(default_factory=list)
