export const queryKeys = {
  me: ["auth", "me"] as const,
  status: ["status"] as const,
  devices: (filters: Record<string, unknown>) => ["devices", filters] as const,
  allDevices: ["devices", "all"] as const,
  device: (id: string) => ["device", id] as const,
  forwards: (deviceId?: string) => ["forwards", deviceId ?? "all"] as const,
  forward: (id: string) => ["forward", id] as const,
  collectors: ["collectors"] as const,
  audit: (filters: Record<string, unknown>) => ["audit", filters] as const,
  lab: ["lab", "state"] as const,
};
