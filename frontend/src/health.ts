export type Readiness = {
  status: "healthy" | "degraded" | "unavailable";
  dependencies: Record<string, { status: string }>;
  limitations?: string[];
};

export async function fetchReadiness(signal?: AbortSignal): Promise<Readiness> {
  const response = await fetch("/health/ready/", {
    headers: { Accept: "application/json" },
    signal,
  });
  if (!response.ok) {
    throw new Error(`Backend readiness returned HTTP ${response.status}`);
  }
  return response.json() as Promise<Readiness>;
}

export function connectivityPresentation(readiness: Readiness) {
  const degraded = readiness.status === "degraded";
  return {
    badge: degraded ? ("warning" as const) : ("success" as const),
    label: degraded ? "Backend connected with limitations" : "Backend connected",
    degraded,
  };
}
