import type { DeviceState } from "../lib/data/contracts";

export function StateDot({ state }: { state: DeviceState | string }) {
  const tone = state === "online" ? "dot-online" : state === "unknown" ? "dot-unknown" : "dot-offline";
  return <span className={`dot ${tone}`} aria-hidden="true" />;
}

export function StateChip({ state }: { state: DeviceState | string }) {
  const tone =
    state === "online" ? "chip-online" : state === "offline" ? "chip-offline" : "chip-warn";
  return (
    <span className={`chip ${tone}`}>
      <StateDot state={state} />
      {state}
    </span>
  );
}
