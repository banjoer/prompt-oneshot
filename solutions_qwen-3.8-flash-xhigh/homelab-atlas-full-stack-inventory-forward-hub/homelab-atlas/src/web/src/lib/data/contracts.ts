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
  type: string;
  ip: string;
  mac: string | null;
  segment: Segment;
  source: string;
  confidence: number;
  lastSeen: string;
  firstSeen?: string;
}

export interface DeviceSummary {
  id: string;
  name: string;
  kind: string;
  state: DeviceState;
  ignored: boolean;
  segment: Segment;
  lastSeen: string;
  intermittent: boolean;
  needsReview: boolean;
  interfaces: InterfaceView[];
  forwardCount: number;
  serviceCount: number;
  notes?: string;
  createdAt?: string;
}

export interface DeviceListResponse {
  items: DeviceSummary[];
  nextCursor: string | null;
}

export interface ServiceView {
  id: string;
  name: string;
  localHost: string;
  localPort: number;
  vpsPort: number | null;
  protocol: string;
  healthPath: string | null;
  enabled: boolean;
}

export interface ListenerView {
  bindAddr: string;
  port: number;
  pid: number | null;
  sshUser: string | null;
  sessionId: string | null;
  observedAt: string;
  ageSeconds?: number | null;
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
  direction: "remote" | "local";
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
  termius: TermiusFields;
  updatedAt: string;
  lastVerifiedAt?: string | null;
  createdAt?: string;
}

export interface ForwardsResponse {
  items: ForwardView[];
  unknownListeners: ListenerView[];
}

export interface ForwardDetailResponse {
  forward: ForwardView;
  listeners: ListenerView[];
  snippet: string;
  termius: TermiusFields;
}

export interface EventView {
  id: number;
  type: string;
  at: string;
  detail: unknown;
}

export interface DeviceHeader {
  id: string;
  name: string;
  kind: string;
  state: DeviceState;
  ignored: boolean;
  notes: string;
  segment: Segment;
  firstSeen: string;
  lastSeen: string;
  intermittent: boolean;
  needsReview: boolean;
}

export interface DeviceDetailResponse {
  device: DeviceHeader;
  interfaces: InterfaceView[];
  services: ServiceView[];
  forwards: ForwardView[];
  events: EventView[];
}

export interface CollectorView {
  id: string;
  name: string;
  kind: string;
  intervalSeconds: number;
  lastSeenAt: string | null;
  ageSeconds: number | null;
  status: "healthy" | "stale" | "offline";
  lastError: string | null;
}

export interface CollectorsResponse {
  items: CollectorView[];
  banner: string | null;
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

export interface CommandView {
  id: string;
  status: "queued" | "running" | "applied" | "failed";
  result: unknown;
  problem: { code?: string; detail?: string } | null;
  createdAt: string;
  updatedAt: string;
  kind: string;
  endpoint: string;
}

export interface QueueDepth {
  name: string;
  ready: number;
  leased: number;
  dead: number;
  acked: number;
}

export interface SeatView {
  name: string;
  state: string;
  pid: number | null;
  since: string;
  restarts: number;
  detail: string | null;
  heartbeatAt: string | null;
}

export interface Counts {
  devices: number;
  online: number;
  offline: number;
  unknown: number;
  ignored: number;
  forwards: number;
  activeForwards: number;
  needsReview: number;
  unknownDevices: number;
  listeners: number;
}

export interface StatusResponse {
  online: boolean;
  appVersion: string;
  libraryRoot: string;
  retrySeconds: number;
  demoClockOffsetSeconds: number;
  seats: SeatView[];
  queues: QueueDepth[];
  counts: Counts;
}

export interface LabStateResponse {
  clockOffsetSeconds: number;
  counts: Counts & { collectors: number; events: number };
  queues: QueueDepth[];
  lastCommand: CommandView | null;
}

export interface DryRunResponse {
  ok: boolean;
  collision: { kind: string; reason: string; listener?: ListenerView } | null;
  declaration: Record<string, unknown>;
  listener: ListenerView | null;
  diff: string[];
  snippet: string;
  termius: TermiusFields;
}

export interface MeResponse {
  authenticated: boolean;
  user: string;
  csrfToken: string;
}

export interface Problem {
  type: string;
  title: string;
  status: number;
  code: string;
  detail: string;
  instance?: string;
}
