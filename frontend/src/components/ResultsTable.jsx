function formatDate(date) {
  if (!date) return "-";

  const value = date.toString();

  if (value.length !== 8) return value;

  const year = value.substring(0, 4);
  const month = value.substring(4, 6);
  const day = value.substring(6, 8);

  return `${day}-${month}-${year}`;
}

function ResultsTable({ response }) {
  if (!response) return null;

  // Only use data if it's actually an array
  const rows = Array.isArray(response.data) ? response.data : [];

  return (
    <div
      style={{
        background: "#fff",
        padding: 25,
        borderRadius: 18,
        boxShadow: "0 8px 20px rgba(0,0,0,.08)",
        marginBottom: 25,
      }}
    >
      <h2
        style={{
          marginTop: 0,
          color: "#1e293b",
        }}
      >
        Retrieved Records ({rows.length})
      </h2>

      <div style={{ overflowX: "auto" }}>
        <table
          style={{
            width: "100%",
            borderCollapse: "collapse",
            marginTop: 15,
          }}
        >
          <thead>
            <tr
              style={{
                background: "#2563eb",
                color: "white",
              }}
            >
              <th style={{ padding: 14 }}>Employee</th>
              <th style={{ padding: 14 }}>Salary</th>
              <th style={{ padding: 14 }}>Join Date</th>
            </tr>
          </thead>

          <tbody>
            {rows.length === 0 ? (
              <tr>
                <td
                  colSpan="3"
                  style={{
                    textAlign: "center",
                    padding: 25,
                  }}
                >
                  No employee records returned.
                </td>
              </tr>
            ) : (
              rows.map((emp, index) => (
                <tr
                  key={index}
                  style={{
                    borderBottom: "1px solid #e5e7eb",
                  }}
                >
                  <td style={{ padding: 14 }}>
                    {emp.name ?? "-"}
                  </td>

                  <td style={{ padding: 14 }}>
                    {typeof emp.salary === "number"
                      ? `₹${emp.salary.toLocaleString("en-IN")}`
                      : "-"}
                  </td>

                  <td style={{ padding: 14 }}>
                    {formatDate(emp.join_date)}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}

export default ResultsTable;