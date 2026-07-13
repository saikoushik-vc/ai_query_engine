function MetricCard({ title, value, color, badge }) {
  return (
    <div
      style={{
        flex: 1,
        background: "#fff",
        borderRadius: 15,
        padding: 20,
        boxShadow: "0 8px 20px rgba(0,0,0,.08)",
        borderTop: `5px solid ${color}`,
        textAlign: "center",
        position: "relative",
      }}
    >
      {badge && (
        <span
          title="Answered from Redis cache"
          style={{
            position: "absolute",
            top: 10,
            right: 12,
            fontSize: 11,
            fontWeight: 700,
            color: "#10b981",
          }}
        >
          ⚡
        </span>
      )}

      <h4
        style={{
          margin: 0,
          color: "#64748b",
          fontWeight: 600,
        }}
      >
        {title}
      </h4>

      <h2
        style={{
          marginTop: 12,
          color: "#0f172a",
        }}
      >
        {value ?? 0} ms
      </h2>
    </div>
  );
}

function MetricsPanel({ response }) {
  if (!response) return null;

  const metrics = response.timing_metrics || {};
  const usedCache = response.explainability?.cache_hit === true;

  return (
    <div
      style={{
        display: "grid",
        gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))",
        gap: 20,
        marginBottom: 30,
      }}
    >
      <MetricCard
        title="LLM Parse"
        value={metrics.parse_time_ms}
        color="#3b82f6"
      />

      <MetricCard
        title="Database"
        value={metrics.db_time_ms}
        color="#10b981"
        badge={usedCache}
      />

      <MetricCard
        title="Python"
        value={metrics.python_time_ms}
        color="#8b5cf6"
      />

      <MetricCard
        title="Summary"
        value={metrics.summary_time_ms}
        color="#f59e0b"
      />

      <MetricCard
        title="Total"
        value={metrics.total_ms}
        color="#ef4444"
      />
    </div>
  );
}

export default MetricsPanel;