export type DeviceState = "online" | "offline" | "unknown";
export type Segment = "home" | "vps" | "other";
export type DeviceKind =
  | "phone"
  | "printer"
  | "laptop"
  | "server"
  | "vps"
  | "shelly"
  | "iot"
  | "other"
  | "unknown";

export type ForwardStatus =
  | "active"
  | "pending"
  | "unverified"
  | "down"
  | "still_listening"
  | "conflict";

export interface InterfaceView {
  id: string;
  type: string;
  ip: string;
  mac: string | null;
  segment: Segment;
  source: string;
  confidence: number;
  lastSeen: string;
  firstSeen: string;
}

export interface DeviceSummary {
  id: string;
  name: string;
  kind: DeviceKind;
  state: DeviceState;
  ignored: boolean;
  segment: Segment;
  lastSeen: string | null;
  intermittent: boolean;
  needsReview: boolean;
  interfaces: InterfaceView[];
  forwardCount: number;
  serviceCount: number;
  notes: string;
}

export interface DeviceList {
  items: DeviceSummary[];
  nextCursor: string | null;
}

export interface ServiceView {
  id: string;
  deviceId: string;
  name: string;
  localHost: string;
  localPort: number;
  vpsPort: number | null;
  protocol: string;
  healthPath: string | null;
  enabled: boolean;
  createdAt: string;
  updatedAt: string;
}

export interface ListenerView {
  bindAddr: string;
  port: number;
  pid: number | null;
  sshUser: string | null;
  sessionId: string | null;
  observedAt: string;
  sourceIp?: string | null;
}

export interface ForwardView {
  id: string;
  deviceId: string;
  deviceName: string | null;
  direction: string;
  bindAddr: string;
  bindPort: number;
  targetHost: string;
  targetPort: number;
  protocol: string;
  enabled: boolean;
  desiredState: "up" | "down";
  status: ForwardStatus;
  listener: ListenerView | null;
  snippet: string;
  termius: { host: string; port: number; remoteForward: string };
  lastVerifiedAt: string | null;
  createdAt: string;
  updatedAt: string;
}

export interface ForwardsResponse {
  items: ForwardView[];
  unknownListeners: ListenerView[];
}

export interface ForwardDetailResponse {
  forward: ForwardView;
  listeners: ListenerView[];
  snippet: string;
  termius: { host: string; port: number; remoteForward: string };
}

export interface EventView {
  id: number;
  deviceId: string | null;
  eventType: string;
  at: string;
  detail: Record<string, unknown> | null;
}

export interface DeviceDetail {
  device: DeviceSummary & { createdAt: string; updatedAt: string };
  interfaces: InterfaceView[];
  services: ServiceView[];
  forwards: ForwardView[];
  events: EventView[];
}

export interface Command {
  id: string;
  status: "queued" | "running" | "applied" | "failed";
  kind?: string;
  result: Record<string, unknown> | null;
  problem: { code?: string; detail?: string } | null;
  createdAt: string;
  updatedAt: string;
}

export interface CollectorView {
  id: string;
  name: string;
  kind: "collector" | "agent" | "self";
  intervalSeconds: number;
  lastSeenAt: string | null;
  lastError: string | null;
  status: "healthy" | "stale" | "offline";
  createdAt: string;
}

export interface CollectorsResponse {
  items: CollectorView[];
  banner: { level: string; code: string; message: string } | null;
}

export interface AuditEntry {
  id: number;
  at: string;
  actor: string;
  action: string;
  entity: string;
  before: unknown;
  after: unknown;
}

export interface AuditResponse {
  items: AuditEntry[];
  nextCursor: string | null;
}

export interface SeatView {
  name: string;
  status: string;
  pid: number | null;
  restarts: number;
  startedAt: string | null;
  updatedAt: string;
  detail: string | null;
}

export interface QueueDepth {
  ready: number;
  leased: number;
  dead: number;
  acked: number;
}

export interface Counts {
  devices: number;
  online: number;
  offline: number;
  unknown: number;
  ignored: number;
  forwards: number;
  activeForwards: number;
  collectors: number;
  events: number;
}

export interface StatusResponse {
  online: boolean;
  appVersion: string;
  libraryRoot: string;
  retrySeconds: number;
  demoClockOffsetSeconds: number;
  seats: SeatView[];
  queues: Record<string, QueueDepth>;
  counts: Counts;
}

export interface LabState {
  clockOffsetSeconds: number;
  counts: Counts;
  queues: Record<string, QueueDepth>;
  lastCommand: Command | null;
  seededDevices: number;
}

export interface DryRun {
  ok: boolean;
  collision: {
    kind: string;
    id?: string;
    deviceId?: string;
    port?: number;
    detail: string;
  } | null;
  declaration: Record<string, unknown>;
  observedListener: ListenerView | null;
  diff: string[];
  snippet: string;
  termius: { host: string; port: number; remoteForward: string };
}

export interface Problem {
  type?: string;
  title?: string;
  status?: number;
  code?: string;
  detail?: string;
  instance?: string;
  errors?: { field: string; message: string }[];
  [key: string]: unknown;
}

export interface MeResponse {
  authenticated: boolean;
  user: string;
  csrfToken: string;
}

export interface LoginResponse {
  user: string;
  csrfToken: string;
}

export interface AuthMe {
  authenticated: boolean;
  user: string | null;
  csrfToken: string | null;
}
