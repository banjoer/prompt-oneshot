export type DeviceState = "online" | "offline" | "unknown";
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
export type Segment = "home" | "vps" | "other";

export interface InterfaceSummary {
  id: string;
  type: string;
  ip: string;
  mac: string | null;
  segment: Segment;
  source: string;
  confidence: number;
  firstSeen?: string;
  lastSeen: string;
  deviceId?: string;
}

export interface DeviceSummary {
  id: string;
  name: string;
  kind: DeviceKind;
  state: DeviceState;
  ignored: boolean;
  segment: Segment;
  lastSeen: string;
  intermittent: boolean;
  needsReview: boolean;
  interfaces: InterfaceSummary[];
  forwardCount: number;
  serviceCount: number;
  notes: string;
  createdAt: string;
  updatedAt: string;
  firstSeen?: string;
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
  sourceIp: string | null;
  startedAt?: string | null;
}

export type ForwardStatus =
  | "active"
  | "pending"
  | "unverified"
  | "down"
  | "still_listening"
  | "conflict";

export interface ForwardView {
  id: string;
  deviceId: string;
  deviceName: string;
  direction: "remote" | "local";
  bindAddr: string;
  bindPort: number;
  targetHost: string;
  targetPort: number;
  protocol: "tcp" | "http";
  enabled: boolean;
  desiredState: "up" | "down";
  status: ForwardStatus;
  lastVerifiedAt: string | null;
  listener: ListenerView | null;
  snippet: string;
  termius: { host: string; port: number; remoteForward: string };
  createdAt: string;
  updatedAt: string;
}

export interface EventView {
  id: number;
  deviceId: string | null;
  eventType: string;
  at: string;
  detail: unknown;
}

export interface DeviceDetail {
  device: DeviceSummary;
  interfaces: InterfaceSummary[];
  services: ServiceView[];
  forwards: ForwardView[];
  events: EventView[];
}

export interface QueueDepth {
  ready: number;
  leased: number;
  dead: number;
}

export interface Counts {
  devices: number;
  online: number;
  offline: number;
  unknown: number;
  ignored: number;
  forwards: number;
  activeForwards: number;
  unknownListeners: number;
  interfaces: number;
  services: number;
  collectors: number;
  audit: number;
  listeners?: number;
}

export interface SeatInfo {
  name: string;
  state: string;
  restarts: number;
  lastError: string | null;
  startedAt: string | null;
}

export interface StatusView {
  online: boolean;
  appVersion: string;
  libraryRoot: string;
  retrySeconds: number;
  demoClockOffsetSeconds: number;
  seats: SeatInfo[];
  queues: Record<string, QueueDepth>;
  counts: Counts;
}

export interface CollectorView {
  id: string;
  name: string;
  kind: "collector" | "agent" | "self";
  intervalS: number;
  lastSeenAt: string | null;
  status: "healthy" | "stale" | "offline";
  lastError: string | null;
  ageSeconds: number | null;
}

export interface CollectorsResponse {
  items: CollectorView[];
  banner: {
    visible: boolean;
    message: string;
    collectorId: string | null;
    status: string;
  };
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
  total: number;
}

export interface CommandView {
  id: string;
  kind?: string;
  endpoint?: string;
  status: "queued" | "running" | "applied" | "failed";
  result: Record<string, unknown> | null;
  problem: { code?: string; detail?: string; title?: string } | null;
  createdAt: string;
  updatedAt: string;
}

export interface ApiProblem {
  type: string;
  title: string;
  status: number;
  code: string;
  detail: string;
  instance?: string;
  collision?: DryRunCollision;
}

export interface DryRunCollision {
  kind: "declared" | "observed";
  bindAddr: string;
  bindPort: number;
  forwardId?: string;
  deviceId?: string;
  sessionId?: string;
  sshUser?: string;
}

export interface DryRun {
  ok: boolean;
  collision: DryRunCollision | null;
  declaration: ForwardDeclaration;
  listener: ListenerView | null;
  diff: string[];
  snippet: string;
  termius: { host: string; port: number; remoteForward: string };
}

export interface ForwardDeclaration {
  deviceId: string;
  direction: "remote" | "local";
  bindAddr: string;
  bindPort: number;
  targetHost: string;
  targetPort: number;
  protocol: "tcp" | "http";
  enabled: boolean;
}

export interface LabState {
  clockOffsetSeconds: number;
  counts: Counts;
  seededCounts: Record<string, number>;
  queues: Record<string, QueueDepth>;
  lastCommand: CommandView | null;
}

export interface AuthMe {
  authenticated: boolean;
  user: string;
  csrfToken: string;
}

export interface EventDetail {
  from?: string;
  to?: string;
  forwardId?: string;
  status?: string;
  listener?: boolean;
  [key: string]: unknown;
}
