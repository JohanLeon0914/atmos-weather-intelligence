import { useQuery } from "@tanstack/react-query";
import { Alert, Badge, Card, Flex, Layout, Skeleton, Space, Tag, Typography } from "antd";

type Readiness = {
  status: "healthy" | "degraded" | "unavailable";
  dependencies: Record<string, { status: string }>;
  limitations?: string[];
};

export async function fetchReadiness(): Promise<Readiness> {
  const response = await fetch("/health/ready/", {
    headers: { Accept: "application/json" },
  });
  if (!response.ok) {
    throw new Error(`Backend readiness returned HTTP ${response.status}`);
  }
  return response.json() as Promise<Readiness>;
}

export function connectivityPresentation(readiness: Readiness) {
  const degraded = readiness.status === "degraded";
  return {
    badge: degraded ? "warning" as const : "success" as const,
    label: degraded ? "Backend connected with limitations" : "Backend connected",
    degraded,
  };
}

function ConnectivityStatus() {
  const readiness = useQuery({
    queryKey: ["backend-readiness"],
    queryFn: fetchReadiness,
    refetchInterval: 30_000,
  });

  if (readiness.isPending) {
    return <Skeleton.Input active aria-label="Checking backend connectivity" size="small" />;
  }

  if (readiness.isError) {
    return (
      <Alert
        type="error"
        showIcon
        message="Backend unavailable"
        description="ATMOS could not reach the API. Check the local services and try again."
      />
    );
  }

  const presentation = connectivityPresentation(readiness.data);
  return (
    <Space direction="vertical" size={4}>
      <Badge
        status={presentation.badge}
        text={presentation.label}
      />
      {presentation.degraded && (
        <Typography.Text type="secondary">
          Redis-dependent caching, real-time distribution, and background jobs are unavailable.
        </Typography.Text>
      )}
    </Space>
  );
}

export function App() {
  return (
    <Layout className="app-shell">
      <Layout.Header className="app-header">
        <Flex align="center" justify="space-between" gap={16} wrap>
          <Space size="middle">
            <div className="brand-mark" aria-hidden="true">A</div>
            <div>
              <Typography.Title level={3} className="brand-title">ATMOS</Typography.Title>
              <Typography.Text className="brand-subtitle">Weather intelligence platform</Typography.Text>
            </div>
          </Space>
          <Tag color="blue">Foundation</Tag>
        </Flex>
      </Layout.Header>
      <Layout.Content className="app-content">
        <div className="content-grid">
          <section aria-labelledby="dashboard-title">
            <Typography.Text className="eyebrow">REAL-TIME ANALYTICS</Typography.Text>
            <Typography.Title id="dashboard-title">Weather dashboard</Typography.Title>
            <Typography.Paragraph className="intro-copy">
              The application foundation is ready. City observations, comparisons, charts, and
              historical analytics will be introduced in later approved phases.
            </Typography.Paragraph>
            <Card className="placeholder-card">
              <Typography.Title level={4}>No weather data yet</Typography.Title>
              <Typography.Paragraph>
                Phase 1 intentionally contains no weather provider calls and no fabricated measurements.
              </Typography.Paragraph>
            </Card>
          </section>
          <aside aria-label="System connectivity">
            <Card title="System status" className="status-card">
              <ConnectivityStatus />
            </Card>
          </aside>
        </div>
      </Layout.Content>
      <Layout.Footer className="app-footer">ATMOS · UTC-first architecture</Layout.Footer>
    </Layout>
  );
}

