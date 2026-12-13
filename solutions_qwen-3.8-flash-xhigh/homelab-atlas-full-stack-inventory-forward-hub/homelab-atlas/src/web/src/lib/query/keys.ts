export const keys = {
  me: ["me"] as const,
  status: ["status"] as const,
  devices: (params: string) => ["devices", params] as const,
  device: (id: string) => ["device", id] as const,
  forwards: (deviceId?: string) => ["forwards", deviceId ?? "all"] as const,
  forward: (id: string) => ["forward", id] as const,
  collectors: ["collectors"] as const,
  audit: (entity: string, action: string) => ["audit", entity, action] as const,
  lab: ["lab"] as const,
  command: (id: string) => ["command", id] as const,
};
