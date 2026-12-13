export type DeviceState = "online" | "offline" | "unknown";
export type Segment = "home" | "vps" | "other";
export type ForwardStatus =
  | "active"
  | "pending"
  | "unverified"
  | "down"
  | "still_listening"
  | "conflict";

export interface InterfaceView {
  id: string;
  deviceId: string;
  type: string;
  ip: string;
  mac: string | null;
  segment: Segment;
  source: string;
  confidence: number;
  firstSeen: string;
  lastSeen: string;
}

export interface DeviceSummary {
  id: string;
  name: string;
  kind: string;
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
  createdAt: string;
  updatedAt: string;
  firstSeen?: string | null;
}

export interface DeviceListResponse {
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
  sessionStartedAt?: string | null;
}

export interface TermiusFields {
  host: string;
  port: number;
  remoteForward: string;
}

export interface ForwardView {
  id: string;
  deviceId: string;
  deviceName: string;
  direction: string;
  bindAddr: string;
  bindPort: number;
  targetHost: string;
  targetPort: number;
  protocol: string;
  enabled: boolean;
  desiredState: string;
  status: ForwardStatus;
  listener: ListenerView | null;
  snippet: string;
  termius: TermiusFields;
  lastVerifiedAt: string | null;
  createdAt: string;
  updatedAt: string;
}

export interface ForwardListResponse {
  items: ForwardView[];
  unknownListeners: ListenerView[];
}

export interface EventView {
  id: number;
  deviceId: string | null;
  eventType: string;
  at: string;
  detail: unknown;
}

export interface DeviceDetailResponse {
  device: DeviceSummary;
  interfaces: InterfaceView[];
  services: ServiceView[];
  forwards: ForwardView[];
  events: EventView[];
}

export interface CollectorView {
  id: string;
  name: string;
  kind: string;
  intervalS: number;
  lastSeenAt: string | null;
  lastError: string | null;
  status: "healthy" | "stale" | "offline";
  ageSeconds: number | null;
  createdAt: string;
}

export interface CollectorListResponse {
  items: CollectorView[];
  banner: { level: string; message: string } | null;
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

export interface AuditListResponse {
  items: AuditEntry[];
  nextCursor: string | null;
}

export type CommandStatus = "queued" | "running" | "applied" | "failed";

export interface CommandView {
  id: string;
  kind: string;
  endpoint: string;
  status: CommandStatus;
  result: unknown;
  problem: ProblemBody | null;
  createdAt: string;
  updatedAt: string;
}

export interface QueueView {
  name: string;
  ready: number;
  leased: number;
  dead: number;
  maxAttempts: number;
  offset: number;
}

export interface SeatView {
  name: string;
  state: string;
  restarts: number | null;
  lastError: string | null;
  startedAt: string | null;
  lastHeartbeatAt: string | null;
  alive: boolean;
}

export interface StatusResponse {
  online: boolean;
  appVersion: string;
  libraryRoot: string;
  retrySeconds: number;
  demoClockOffsetSeconds: number;
  seats: SeatView[];
  queues: QueueView[];
  counts: {
    devices: number;
    online: number;
    offline: number;
    unknown: number;
    forwards: number;
    activeForwards: number;
    unknownListeners: number;
    collectors: number;
  };
  probeMode: string;
  generatedAt: string;
}

export interface LabStateResponse {
  clockOffsetSeconds: number;
  counts: Record<string, number>;
  queues: QueueView[];
  lastCommand: CommandView | null;
  homeCollectorStatus: string;
}

export interface AuthMe {
  authenticated: boolean;
  user: string;
  csrfToken: string;
}

export interface LoginResponse {
  user: string;
  csrfToken: string;
}

export interface DryRunDeclaration {
  deviceId: string | null;
  direction: string;
  bindAddr: string;
  bindPort: number;
  targetHost: string;
  targetPort: number;
  protocol: string;
  enabled: number;
}

export interface DryRunResponse {
  ok: boolean;
  collisions: Array<{
    kind: string;
    bindAddr: string;
    port: number;
    forwardId?: string;
    deviceId?: string;
  }>;
  declaration: DryRunDeclaration;
  observed: ListenerView | null;
  diff: string[];
  snippet: string;
  termius: TermiusFields;
  warnings: string[];
}

export interface ProblemBody {
  type?: string;
  title: string;
  status: number;
  code: string;
  detail: string;
  instance?: string;
  errors?: Array<{ loc: string[]; msg: string; type?: string }>;
  collisions?: unknown[];
  [key: string]: unknown;
}
