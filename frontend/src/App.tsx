import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert, App as AntApp, Badge, Button, Card, Col, ConfigProvider, DatePicker, Empty, Flex,
  Layout, Pagination, Row, Select, Skeleton, Space, Statistic, Tag, Tooltip, Typography, theme,
} from "antd";
import {
  CloudDownloadOutlined, CloudSyncOutlined, DashboardOutlined, FieldTimeOutlined,
  LoadingOutlined, ReloadOutlined, ThunderboltOutlined, WifiOutlined,
} from "@ant-design/icons";
import dayjs, { type Dayjs } from "dayjs";
import { connectivityPresentation, fetchReadiness } from "./health";
import {
  ApiError, downloadExport, errorMessage, fetchCities, fetchDashboard, fetchHistory, resolveCity,
  refreshCities, renewMonitoring, searchCities, type City, type DashboardCity, type Freshness, type Observation,
} from "./features/weather/api";
import type { Metric } from "./features/weather/WeatherChart";
import { useWeatherSocket } from "./features/weather/useWeatherSocket";

const WeatherChart = lazy(() => import("./features/weather/WeatherChart").then((module) => ({ default: module.WeatherChart })));
const AgentAssistant = lazy(() => import("./features/agent/AgentAssistant").then((module) => ({ default: module.AgentAssistant })));

const cityColors = ["#61c7f2", "#f2b45b"] as const;
const historyPageSizes = [20, 50, 100];
type DateRange = [Dayjs, Dayjs];

function DeferredAgentSection() {
  const section = useRef<HTMLElement | null>(null);
  const [visible, setVisible] = useState(() => typeof IntersectionObserver === "undefined");
  useEffect(() => {
    if (!section.current) return;
    if (typeof IntersectionObserver === "undefined") return;
    const observer = new IntersectionObserver((entries) => {
      if (entries.some((entry) => entry.isIntersecting)) {
        setVisible(true);
        observer.disconnect();
      }
    }, { rootMargin: "240px" });
    observer.observe(section.current);
    return () => observer.disconnect();
  }, []);
  return (
    <section ref={section} id="assistant" aria-label="ATMOS AI assistant" className="agent-section">
      {visible
        ? <Suspense fallback={<Card className="agent-card"><Skeleton active paragraph={{ rows: 5 }} /></Card>}><AgentAssistant /></Suspense>
        : <Card className="agent-card agent-deferred"><span className="section-label">ATMOS AI</span><Typography.Text>Open this section to load the weather assistant.</Typography.Text></Card>}
    </section>
  );
}

function utcIso(value: Dayjs): string {
  return value.toDate().toISOString();
}

function freshnessFor(city: DashboardCity, serverNow?: string, elapsedSeconds = 0): Freshness & { age: number } {
  const observedAt = new Date(city.latest.observation_timestamp).getTime();
  const serverTimestamp = serverNow ? new Date(serverNow).getTime() : Number.NaN;
  const age = Number.isFinite(observedAt) && Number.isFinite(serverTimestamp)
    ? Math.max(0, Math.floor((serverTimestamp - observedAt) / 1000) + elapsedSeconds)
    : city.freshness.age_seconds + elapsedSeconds;
  return {
    ...city.freshness,
    age,
    is_stale: city.freshness.source === "database_fallback" || age > city.freshness.freshness_ttl_seconds,
  };
}

function ageLabel(seconds: number): string {
  if (seconds < 60) return `${seconds}s ago`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)}h ago`;
  return `${Math.floor(seconds / 86400)}d ago`;
}

function formatDate(value: string): string {
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(new Date(value));
}

function sourceLabel(source: string): string {
  if (source === "database_fallback") return "Database fallback";
  if (source === "provider_cooldown") return "Provider refresh interval";
  if (source === "demo") return "Demo provider";
  if (source === "provider") return "Provider response";
  if (source === "cache") return "Redis cache";
  return source.replaceAll("_", " ");
}

function FreshnessTag({ city, serverNow, elapsedSeconds }: { city: DashboardCity; serverNow?: string; elapsedSeconds: number }) {
  const freshness = freshnessFor(city, serverNow, elapsedSeconds);
  const isDemo = city.latest.provider === "demo" || freshness.source === "demo";
  return (
    <Space size={[6, 6]} wrap className="status-tags">
      <Tag color={isDemo ? "gold" : freshness.is_stale ? "orange" : "green"}>
        {isDemo ? "Synthetic demo" : "Real provider data"}
      </Tag>
      <Tag color={freshness.is_stale ? "orange" : "green"}>{freshness.is_stale ? "Stale observation" : "Fresh observation"}</Tag>
      <Tag>{sourceLabel(freshness.source)}</Tag>
      <Tag>Provider: {city.latest.provider}</Tag>
      {freshness.source === "database_fallback" && <Tag color="orange">Provider fallback</Tag>}
    </Space>
  );
}

function WeatherCard({ item, loading, error, color, serverNow, elapsedSeconds }: { item?: DashboardCity; loading: boolean; error?: boolean; color: string; serverNow?: string; elapsedSeconds: number }) {
  if (loading && !item) return <Card className="weather-card"><Skeleton active paragraph={{ rows: 3 }} /></Card>;
  if (!item) {
    return <Card className="weather-card empty-weather">
      <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={error ? "Weather data is unavailable" : "No observation stored yet"} />
      <Typography.Text type="secondary">No measurements are shown until the backend returns an observation.</Typography.Text>
    </Card>;
  }
  const freshness = freshnessFor(item, serverNow, elapsedSeconds);
  const observedDate = new Date(item.latest.observation_timestamp);
  const observedText = Number.isFinite(observedDate.getTime()) ? formatDate(item.latest.observation_timestamp) : "Observation time unavailable";
  return (
    <Card className="weather-card" data-testid={`weather-card-${item.city.id}`}>
      <Flex align="flex-start" justify="space-between" gap={12}>
        <div>
          <Typography.Text className="card-kicker">CURRENT OBSERVATION</Typography.Text>
          <Typography.Title level={4} className="city-name">{item.city.name}<span>, {item.city.country_code}</span></Typography.Title>
        </div>
        <span className="city-dot" style={{ background: color }} aria-hidden="true" />
      </Flex>
      <Flex align="baseline" gap={7} className="temperature-line">
        <span className="temperature-value">{item.latest.temperature_c.toFixed(1)}</span>
        <span className="temperature-unit">°C</span>
      </Flex>
      <Row gutter={[16, 12]} className="metric-row">
        <Col span={12}><Statistic title="Humidity" value={item.latest.humidity_percent} suffix="%" /></Col>
        <Col span={12}><Statistic title="Wind speed" value={item.latest.wind_speed_mps} precision={1} suffix="m/s" /></Col>
      </Row>
      <div className="observation-meta">
        <span><FieldTimeOutlined /> Observed {observedText}</span>
        <span>Age {ageLabel(freshness.age)}</span>
      </div>
      <FreshnessTag city={item} serverNow={serverNow} elapsedSeconds={elapsedSeconds} />
      {item.freshness.fallback_reason && (
        <Typography.Text className="fallback-note">Fallback: {item.freshness.fallback_reason.replaceAll("_", " ")}</Typography.Text>
      )}
    </Card>
  );
}

function AppContent() {
  const { message } = AntApp.useApp();
  const queryClient = useQueryClient();
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [citySearch, setCitySearch] = useState("");
  const [debouncedCitySearch, setDebouncedCitySearch] = useState("");
  const [discoveredCities, setDiscoveredCities] = useState<City[]>([]);
  const [rangePreset, setRangePreset] = useState<"24h" | "7d" | "30d">("24h");
  const [range, setRange] = useState<DateRange>(() => [dayjs().subtract(24, "hour"), dayjs()]);
  const [tableRange, setTableRange] = useState<DateRange>(() => [dayjs().subtract(24, "hour"), dayjs()]);
  const [historyCityId, setHistoryCityId] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [compareMetric, setCompareMetric] = useState<Metric>("temperature_c");
  const [clock, setClock] = useState(0);
  const [monitoringIssue, setMonitoringIssue] = useState<string | null>(null);

  const readiness = useQuery({ queryKey: ["readiness"], queryFn: ({ signal }) => fetchReadiness(signal), staleTime: 10_000, refetchInterval: 30_000, retry: 1 });
  const citiesQuery = useQuery({ queryKey: ["cities"], queryFn: ({ signal }) => fetchCities(signal), staleTime: 5 * 60_000, retry: 1 });
  useEffect(() => {
    const timer = window.setTimeout(() => setDebouncedCitySearch(citySearch.trim()), 600);
    return () => clearTimeout(timer);
  }, [citySearch]);
  const parsedSearch = useMemo(() => {
    const match = debouncedCitySearch.match(/^(.+?),\s*([a-z]{2})$/i);
    return match
      ? { name: match[1].trim(), countryCode: match[2].toUpperCase() }
      : { name: debouncedCitySearch, countryCode: "" };
  }, [debouncedCitySearch]);
  const searchSettled = citySearch.trim() === debouncedCitySearch;
  const citySearchQuery = useQuery({
    queryKey: ["city-discovery", parsedSearch.name, parsedSearch.countryCode],
    queryFn: ({ signal }) => searchCities(parsedSearch.name, parsedSearch.countryCode, signal),
    enabled: searchSettled && parsedSearch.name.length >= 2,
    staleTime: 5 * 60_000,
    retry: 0,
  });
  const searchedCities = useMemo(
    () => searchSettled ? citySearchQuery.data?.results ?? [] : [],
    [searchSettled, citySearchQuery.data],
  );
  const cities = useMemo(() => [...new Map([...(citiesQuery.data ?? []), ...discoveredCities, ...searchedCities].map((city) => [city.id, city])).values()], [citiesQuery.data, discoveredCities, searchedCities]);
  const cityCandidates = searchSettled ? citySearchQuery.data?.candidates ?? [] : [];
  const activeCityIds = useMemo(() => selectedIds.length === 2 ? selectedIds : cities.length >= 2 ? cities.slice(0, 2).map((city) => city.id) : selectedIds, [cities, selectedIds]);
  const activeHistoryCityId = historyCityId || activeCityIds[0] || "";

  const interval = rangePreset === "24h" ? "raw" : "hour";
  const dashboardFrom = utcIso(range[0]);
  const dashboardTo = utcIso(range[1]);
  const reconcile = useCallback(() => {
    void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
    void queryClient.invalidateQueries({ queryKey: ["history"] });
  }, [queryClient]);
  const onWeatherEvent = useCallback((event: Parameters<Parameters<typeof useWeatherSocket>[1]>[0]) => {
    // Payloads are hints; the coalesced REST reconciliation in the socket manager is authoritative.
    void event;
  }, []);
  const socketStatus = useWeatherSocket(activeCityIds, onWeatherEvent, reconcile);
  const dashboardQuery = useQuery({
    queryKey: ["dashboard", [...activeCityIds].sort(), dashboardFrom, dashboardTo, interval],
    queryFn: ({ signal }) => fetchDashboard(activeCityIds, dashboardFrom, dashboardTo, interval, signal),
    enabled: activeCityIds.length === 2,
    staleTime: 15_000,
    retry: (failureCount, error) => !(error instanceof ApiError && error.status < 500) && failureCount < 1,
    refetchInterval: socketStatus === "connected" ? false : 30_000,
  });
  const historyFrom = utcIso(tableRange[0]);
  const historyTo = utcIso(tableRange[1]);
  const historyQuery = useQuery({
    queryKey: ["history", activeHistoryCityId, historyFrom, historyTo, page, pageSize],
    queryFn: ({ signal }) => fetchHistory(activeHistoryCityId, historyFrom, historyTo, page, pageSize, signal),
    enabled: !!activeHistoryCityId,
    staleTime: 30_000,
    retry: 1,
    placeholderData: (previous) => previous,
  });
  const dashboardLoading = citiesQuery.isPending || (activeCityIds.length === 2 && dashboardQuery.isPending) || dashboardQuery.isFetching;
  const historyLoading = citiesQuery.isPending || (!!activeHistoryCityId && historyQuery.isPending) || historyQuery.isFetching;

  useEffect(() => {
    const timer = window.setInterval(() => setClock(Date.now()), 15_000);
    return () => clearInterval(timer);
  }, []);

  useEffect(() => {
    if (!activeCityIds.length) return;
    let active = true;
    const renew = async () => {
      if (document.visibilityState !== "visible") return;
      try {
        await renewMonitoring(activeCityIds);
        if (active) setMonitoringIssue(null);
      } catch (error) {
        if (active) setMonitoringIssue(error instanceof ApiError && error.status === 409
          ? "The monitored-city limit has been reached. Dashboard reads still work; scheduled refresh may not include these cities."
          : "City monitoring could not be renewed. Live display and historical reads remain available while the service recovers.");
        if (active && error instanceof ApiError && error.status === 409) {
          message.warning("Monitoring limit reached. Refresh may not be scheduled for these cities.");
        }
      }
    };
    const initialRenewal = window.setTimeout(() => void renew(), 0);
    const timer = window.setInterval(() => void renew(), 20 * 60_000);
    document.addEventListener("visibilitychange", renew);
    return () => {
      active = false;
      clearTimeout(initialRenewal);
      clearInterval(timer);
      document.removeEventListener("visibilitychange", renew);
    };
  }, [message, activeCityIds]);

  const refreshMutation = useMutation({
    mutationFn: () => refreshCities(activeCityIds),
    onSuccess: () => { message.success("Refresh request completed. The backend may have reused an existing observation."); reconcile(); },
    onError: (error) => message.error(errorMessage(error)),
  });

  const exportMutation = useMutation({
    mutationFn: () => downloadExport(activeHistoryCityId, historyFrom, historyTo),
    onSuccess: ({ blob, filename }) => {
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = filename;
      anchor.click();
      URL.revokeObjectURL(url);
      message.success("CSV export downloaded.");
    },
    onError: (error) => message.error(errorMessage(error)),
  });

  const chartSeries = useMemo(() => (dashboardQuery.data?.cities ?? []).map((item, index) => ({
    name: `${item.city.name}, ${item.city.country_code}`,
    color: cityColors[index % cityColors.length],
    points: item.series,
  })), [dashboardQuery.data]);
  const dashboardRows = useMemo(() => dashboardQuery.data?.cities ?? [], [dashboardQuery.data]);
  const elapsedSinceDashboardFetch = dashboardQuery.dataUpdatedAt && clock
    ? Math.max(0, Math.floor((clock - dashboardQuery.dataUpdatedAt) / 1000))
    : 0;
  const currentComparison = useMemo(() => dashboardRows.map((item, index) => ({
    name: `${item.city.name}, ${item.city.country_code}`,
    color: cityColors[index % cityColors.length],
    points: [{ timestamp: item.latest.observation_timestamp, [compareMetric]: item.latest[compareMetric] } as DashboardCity["series"][number]],
  })), [dashboardRows, compareMetric]);
  const connectivity = readiness.data ? connectivityPresentation(readiness.data) : null;
  const socketView = {
    connecting: { badge: "processing" as const, label: "Connecting" },
    connected: { badge: "success" as const, label: "Real-time connected" },
    reconnecting: { badge: "warning" as const, label: "Reconnecting" },
    disconnected: { badge: "default" as const, label: "Updates paused" },
    unavailable: { badge: "error" as const, label: "Real-time unavailable" },
  }[socketStatus];

  const updateRangePreset = (preset: "24h" | "7d" | "30d") => {
    setRangePreset(preset);
    const hours = preset === "24h" ? 24 : preset === "7d" ? 168 : 720;
    setRange([dayjs().subtract(hours, "hour"), dayjs()]);
  };
  const updateTableRange = (values: [Dayjs | null, Dayjs | null] | null) => {
    if (!values?.[0] || !values[1]) return;
    if (values[1].diff(values[0], "day", true) > 31) {
      message.error("History range cannot exceed 31 days.");
      return;
    }
    setPage(1);
    setTableRange([values[0], values[1]]);
  };
  const selectCity = async (index: number, selectedValue: string) => {
    let cityId = selectedValue;
    if (selectedValue.startsWith("candidate:")) {
      const candidateToken = selectedValue.slice("candidate:".length);
      try {
        const resolved = await resolveCity(candidateToken);
        cityId = resolved.city.id;
        setDiscoveredCities((current) => current.some((city) => city.id === cityId) ? current : [...current, resolved.city]);
        void queryClient.invalidateQueries({ queryKey: ["cities"] });
        if (resolved.created) message.success(`${resolved.city.name}, ${resolved.city.country_code} added to the city catalog.`);
      } catch (error) {
        message.error(errorMessage(error));
        return;
      }
    }
    setSelectedIds((current) => {
      const next = [...(current.length === 2 ? current : cities.slice(0, 2).map((city) => city.id))];
      next[index] = cityId;
      return next[0] && next[1] && next[0] !== next[1] ? next : current;
    });
    setCitySearch("");
  };

  const cityOptionsFor = (index: number) => [
    ...cities.map((city) => ({
      value: city.id,
      label: `${city.name}, ${city.country_code}`,
      disabled: activeCityIds[1 - index] === city.id,
    })),
    ...cityCandidates.map((candidate) => ({
      value: `candidate:${candidate.candidate_token}`,
      label: `${candidate.name}, ${candidate.country_code}${candidate.state ? ` · ${candidate.state}` : ""} — add city`,
    })),
  ];

  return (
    <Layout className="app-shell">
      <Layout.Header className="app-header">
        <div className="header-inner">
          <Space size={12} className="brand-lockup">
            <div className="brand-mark" aria-hidden="true"><span>Ａ</span></div>
            <div><Typography.Title level={4} className="brand-title">ATMOS</Typography.Title><Typography.Text className="brand-subtitle">WEATHER INTELLIGENCE</Typography.Text></div>
          </Space>
          <nav aria-label="Dashboard navigation" className="header-nav"><a className="nav-active" href="#overview"><DashboardOutlined /> Overview</a><a href="#history"><FieldTimeOutlined /> History</a><a href="#assistant"><ThunderboltOutlined /> AI assistant</a></nav>
          <div className="header-status">
            <Tooltip title={readiness.data?.limitations?.join(", ") || "API readiness status"}>
              <span className="status-pill"><Badge status={readiness.isPending ? "processing" : readiness.isError ? "error" : connectivity?.badge ?? "default"} />{readiness.isPending ? "Checking API" : readiness.isError ? "API unavailable" : connectivity?.label}</span>
            </Tooltip>
            <span className="socket-pill"><Badge status={socketView.badge} /><WifiOutlined /> {socketView.label}</span>
          </div>
        </div>
      </Layout.Header>

      <Layout.Content className="dashboard-content">
        <section className="hero" id="overview">
          <div>
            <Typography.Text className="eyebrow">WEATHER OBSERVABILITY / DASHBOARD</Typography.Text>
            <Typography.Title level={1}>Weather, in context.</Typography.Title>
            <Typography.Paragraph>Compare current conditions and persisted observations across two cities.</Typography.Paragraph>
          </div>
          <div className="hero-actions">
            <div className="sync-copy"><span>LAST SYNC</span><strong>{dashboardQuery.dataUpdatedAt ? `${ageLabel(Math.floor(Math.max(0, ((clock || dashboardQuery.dataUpdatedAt) - dashboardQuery.dataUpdatedAt) / 1000)))}` : "Waiting for API"}</strong></div>
            <Button icon={<ReloadOutlined />} loading={refreshMutation.isPending} disabled={activeCityIds.length !== 2} onClick={() => refreshMutation.mutate()} type="primary">Refresh cities</Button>
          </div>
        </section>

        {readiness.data?.status === "degraded" && <Alert className="degraded-alert" type="warning" showIcon title="Service is running in degraded mode" description="PostgreSQL-backed history remains authoritative. Redis-backed freshness, leases, background refresh and cross-process live delivery may be limited." />}
        {readiness.isError && <Alert className="degraded-alert" type="error" showIcon title="Backend unavailable" description="Previously loaded values may remain visible. They are not presented as a new observation; retry when the API returns." action={<Button size="small" onClick={() => void readiness.refetch()}>Retry</Button>} />}
        {citiesQuery.isError && <Alert className="degraded-alert" type="error" showIcon title="Could not load city catalog" description={errorMessage(citiesQuery.error)} action={<Button size="small" onClick={() => void citiesQuery.refetch()}>Retry</Button>} />}
        {citySearchQuery.isError && <Alert className="degraded-alert" type="warning" showIcon title="City search unavailable" description={errorMessage(citySearchQuery.error)} />}
        {!citiesQuery.isPending && !citiesQuery.isError && cities.length === 0 && <Alert className="degraded-alert" type="info" showIcon title="No cities are available" description="The backend city catalog is empty. Add or configure cities through the backend before comparing weather." />}
        {monitoringIssue && <Alert className="degraded-alert" type="warning" showIcon title="Monitoring lease unavailable" description={monitoringIssue} />}

        <section className="selector-panel" aria-label="City comparison controls">
          <div className="section-label"><span className="section-index">01</span><span>COMPARE CITIES</span></div>
          <Row gutter={[16, 12]} align="middle">
            {([0, 1] as const).map((index) => (
              <Col xs={24} md={8} key={index}>
                <label className="field-label" htmlFor={`city-select-${index}`}>{index === 0 ? "CITY A" : "CITY B"}</label>
                <Select
                  id={`city-select-${index}`}
                  aria-label={index === 0 ? "Select city A" : "Select city B"}
                  className="city-select"
                  value={activeCityIds[index] || undefined}
                  loading={citiesQuery.isPending || (citySearch.trim().length >= 2 && (!searchSettled || citySearchQuery.isFetching))}
                  showSearch
                  filterOption={false}
                  onSearch={setCitySearch}
                  onChange={(value) => void selectCity(index, value)}
                  options={cityOptionsFor(index)}
                  placeholder="Search city or type city, CC"
                  notFoundContent={citiesQuery.isPending || citySearch.trim().length >= 2 && (!searchSettled || citySearchQuery.isFetching)
                    ? <LoadingOutlined />
                    : citySearchQuery.data?.geocoding_status === "unavailable"
                      ? "Local results only; provider search unavailable"
                      : cityCandidates.length === 0 && searchedCities.length === 0
                        ? "No matching cities"
                        : null}
                />
              </Col>
            ))}
            <Col xs={24} md={8}>
              <label className="field-label" htmlFor="range-select">HISTORICAL WINDOW</label>
              <Select id="range-select" aria-label="Historical window" className="range-select" value={rangePreset} onChange={updateRangePreset} options={[{ value: "24h", label: "Last 24 hours · raw observations" }, { value: "7d", label: "Last 7 days · hourly aggregates" }, { value: "30d", label: "Last 30 days · hourly aggregates" }]} />
            </Col>
          </Row>
        </section>

        <section className="current-section" aria-labelledby="current-heading">
          <div className="section-heading"><div><div className="section-label"><span className="section-index">02</span><span>NOW</span></div><Typography.Title level={2} id="current-heading">Current conditions</Typography.Title></div><span className="observation-disclaimer"><CloudSyncOutlined /> Times shown in your local timezone · freshness uses observation time</span></div>
          <Row gutter={[16, 16]}>
            {[0, 1].map((index) => {
              const item = dashboardRows.find((value) => value.city.id === activeCityIds[index]);
              return <Col xs={24} lg={12} key={activeCityIds[index] || index}><WeatherCard item={item} loading={dashboardLoading} error={dashboardQuery.isError || citiesQuery.isError} color={cityColors[index]} serverNow={dashboardQuery.data?.generated_at} elapsedSeconds={elapsedSinceDashboardFetch} /></Col>;
            })}
          </Row>
          {dashboardQuery.isError && <Alert className="inline-alert" type="error" showIcon title="Current conditions could not be updated" description={errorMessage(dashboardQuery.error)} action={<Button size="small" onClick={() => void dashboardQuery.refetch()}>Retry</Button>} />}
        </section>

        <section className="analytics-section" aria-labelledby="analytics-heading">
          <div className="section-heading"><div><div className="section-label"><span className="section-index">03</span><span>ANALYTICS</span></div><Typography.Title level={2} id="analytics-heading">Observation history</Typography.Title></div><div className="range-caption"><FieldTimeOutlined /> {formatDate(dashboardFrom)} — {formatDate(dashboardTo)} <span>· local display, UTC API</span></div></div>
          {dashboardLoading ? <Card className="chart-card"><Skeleton active paragraph={{ rows: 6 }} /></Card> :
            dashboardRows.length > 0 ? <>
              <Row gutter={[16, 16]}>
                {(["temperature_c", "humidity_percent", "wind_speed_mps"] as const).map((metric) => (
                  <Col xs={24} xl={8} key={metric}>
                    <Card className="chart-card" title={metric === "temperature_c" ? "Temperature trend" : metric === "humidity_percent" ? "Humidity trend" : "Wind speed trend"}>
                      {chartSeries.some((series) => series.points.length) ? <Suspense fallback={<Skeleton active paragraph={{ rows: 5 }} />}><WeatherChart metric={metric} series={chartSeries} maxGapMilliseconds={rangePreset === "24h" ? 1_800_000 : 5_400_000} /></Suspense> : <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="No observations in this time window" />}
                    </Card>
                  </Col>
                ))}
              </Row>
              <Card className="comparison-card" title={<Flex justify="space-between" align="center" wrap gap={12}><span>Latest city comparison</span><Select aria-label="Comparison metric" value={compareMetric} onChange={setCompareMetric} options={[{ value: "temperature_c", label: "Temperature · °C" }, { value: "humidity_percent", label: "Humidity · %" }, { value: "wind_speed_mps", label: "Wind speed · m/s" }]} /></Flex>}>
                {currentComparison.some((series) => series.points[0] != null) ? <Suspense fallback={<Skeleton active paragraph={{ rows: 3 }} />}><WeatherChart comparison metric={compareMetric} series={currentComparison} /></Suspense> : <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="No comparable observations" />}
              </Card>
            </> : <Card className="chart-card"><Empty description={activeCityIds.length < 2 ? "Choose two distinct cities to compare observations" : "No observations exist in this time window"} /></Card>}
          {(dashboardQuery.isError || citiesQuery.isError) && dashboardRows.length === 0 && !dashboardLoading && <Alert className="inline-alert" type="warning" showIcon title="Charts unavailable" description="The dashboard could not retrieve a current snapshot. Historical table access may still work." />}
        </section>

        <section className="history-section" id="history" aria-labelledby="history-heading">
          <div className="section-heading"><div><div className="section-label"><span className="section-index">04</span><span>RECORDS</span></div><Typography.Title level={2} id="history-heading">Historical observations</Typography.Title></div>
            <Button icon={<CloudDownloadOutlined />} loading={exportMutation.isPending} disabled={!activeHistoryCityId || exportMutation.isPending} onClick={() => exportMutation.mutate()}>Export CSV</Button>
          </div>
          <Card className="history-card">
            <Flex className="history-filters" align="end" wrap gap={16}>
              <div className="history-filter"><label className="field-label" htmlFor="history-city">CITY</label><Select id="history-city" aria-label="History city filter" value={activeHistoryCityId || undefined} onChange={(value) => { setHistoryCityId(value); setPage(1); }} options={cities.map((city) => ({ value: city.id, label: `${city.name}, ${city.country_code}` }))} placeholder="Select a city" /></div>
              <div className="history-filter date-filter"><label className="field-label" htmlFor="history-dates">LOCAL TIME · MAX 31 DAYS</label><DatePicker.RangePicker id="history-dates" aria-label="History date range" showTime format="YYYY-MM-DD HH:mm" value={tableRange} onChange={updateTableRange} /></div>
              <div className="history-count">{historyQuery.data ? `${historyQuery.data.count.toLocaleString()} observations` : "—"}</div>
            </Flex>
            {historyQuery.isError && <Alert className="inline-alert" type="error" showIcon title="History could not be loaded" description={errorMessage(historyQuery.error)} action={<Button size="small" onClick={() => void historyQuery.refetch()}>Retry</Button>} />}
            <div className="table-wrap" aria-busy={historyQuery.isFetching}>
              <table className="observations-table">
                <thead><tr><th>Observation time</th><th>City</th><th>Temperature</th><th>Humidity</th><th>Wind</th><th>Provider</th></tr></thead>
                <tbody>
                  {historyLoading ? <tr><td colSpan={6}><Skeleton active paragraph={{ rows: 3 }} /></td></tr> : historyQuery.data?.results.map((row: Observation) => <tr key={row.id}>
                    <td><time dateTime={row.observation_timestamp}>{formatDate(row.observation_timestamp)}</time></td><td>{row.city.name}, {row.city.country_code}</td><td>{row.temperature_c.toFixed(1)} °C</td><td>{row.humidity_percent} %</td><td>{row.wind_speed_mps.toFixed(1)} m/s</td><td><Tag color={row.provider === "demo" ? "gold" : "default"}>{row.provider === "demo" ? "Synthetic demo" : row.provider}</Tag></td>
                  </tr>)}
                  {!historyLoading && !historyQuery.isError && (!activeHistoryCityId || historyQuery.data?.results.length === 0) && <tr><td colSpan={6}><Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={activeHistoryCityId ? "No observations match these filters" : "Choose a city to view its observations"} /></td></tr>}
                </tbody>
              </table>
            </div>
            <Flex justify="space-between" align="center" wrap gap={12} className="pagination-row">
              <Typography.Text type="secondary">Page results are fetched from the backend.</Typography.Text>
              <Space size={10}>
                <Select aria-label="Rows per page" value={pageSize} options={historyPageSizes.map((value) => ({ value, label: `${value} / page` }))} onChange={(nextSize) => { setPage(1); setPageSize(nextSize); }} />
                <Pagination current={page} pageSize={pageSize} total={historyQuery.data?.count ?? 0} onChange={(nextPage) => setPage(nextPage)} showTotal={(total, bounds) => `${bounds[0]}–${bounds[1]} of ${total}`} />
              </Space>
            </Flex>
          </Card>
          <Typography.Text className="history-note">Historical records are immutable observations from PostgreSQL. CSV uses the same city and UTC date filters and enforces server-side export limits.</Typography.Text>
        </section>

        <DeferredAgentSection />

        <footer className="dashboard-footer"><span>ATMOS · Weather Intelligence</span><span><ThunderboltOutlined /> REST is authoritative · WebSocket events are best-effort notifications</span></footer>
      </Layout.Content>
    </Layout>
  );
}

export function App() {
  return <ConfigProvider theme={{ algorithm: theme.darkAlgorithm, token: {
    colorPrimary: "#61c7f2", colorInfo: "#61c7f2", colorBgBase: "#09111e", colorBgContainer: "#101b2a",
    colorBorder: "#26364a", colorText: "#e7eef7", colorTextSecondary: "#96a8bd", borderRadius: 12,
    fontFamily: "Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif",
  } }}><AntApp><AppContent /></AntApp></ConfigProvider>;
}
