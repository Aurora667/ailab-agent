/** Keep graph checkpoints and stream delivery available after a disconnect. */
export const durableRunOptions = {
  streamResumable: true,
  onDisconnect: "continue",
  durability: "sync",
} as const;
