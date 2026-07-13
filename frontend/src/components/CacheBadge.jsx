function CacheBadge({ response }) {
  if (!response) return null;

  const usedCache = response.explainability?.cache_hit === true;
  const strategy = response.explainability?.execution_strategy;

  return (
    <div
      style={{
        display: "flex",
        alignItems: "center",
        gap: 10,
        background: usedCache ? "#ecfdf5" : "#f1f5f9",
        border: `1px solid ${usedCache ? "#10b981" : "#cbd5e1"}`,
        borderRadius: 12,
        padding: "12px 18px",
        marginBottom: 25,
      }}
    >
      <span
        style={{
          fontSize: 13,
          fontWeight: 700,
          padding: "4px 10px",
          borderRadius: 999,
          color: "#fff",
          background: usedCache ? "#10b981" : "#94a3b8",
          letterSpacing: 0.3,
        }}
      >
        {usedCache ? "⚡ REDIS CACHE" : "🗄️ AEROSPIKE SCAN"}
      </span>

      <span
        style={{
          fontSize: 14,
          color: "#475569",
        }}
      >
        {strategy || "No query run yet."}
      </span>
    </div>
  );
}

export default CacheBadge;