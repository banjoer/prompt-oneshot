export const keys = {
  me: ["me"] as const,
  status: ["status"] as const,
  devices: (params: Record<string, string>) => ["devices", params] as const,
  allDevices: ["devices", "all"] as const,
  device: (id: string) => ["device", id] as const,
  forwards: (deviceId: string) => ["forwards", deviceId || "all"] as const,
  collectors: ["collectors"] as const,
  audit: (params: Record<string, string>) => ["audit", params] as const,
  auditActions: ["audit", "actions"] as const,
  lab: ["lab"] as const,
};
