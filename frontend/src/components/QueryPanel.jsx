import { useState } from "react";
import api from "../services/api";

function QueryPanel({ setResponse }) {
  const [question, setQuestion] = useState("");
  const [loading, setLoading] = useState(false);

  const handleSearch = async () => {
    if (!question.trim()) {
      alert("Please enter a question.");
      return;
    }

    setLoading(true);

    try {
      const res = await api.post("/query", {
        question,
        output_format: "natural_language",
      });

      setResponse(res.data);
    } catch (err) {
      console.error(err);

      alert(
        err.response?.data?.detail ||
        "Unable to connect to the backend."
      );
    } finally {
      setLoading(false);
    }
  };

  return (
    <div
      style={{
        background: "#ffffff",
        borderRadius: 18,
        padding: 30,
        marginBottom: 25,
        boxShadow: "0 8px 25px rgba(0,0,0,.08)",
      }}
    >
      <h2
        style={{
          marginTop: 0,
          marginBottom: 20,
          color: "#1e293b",
        }}
      >
        Ask your AI
      </h2>

      <textarea
        rows={5}
        placeholder="Example: Which employees joined after 2023 and earn more than 18 LPA?"
        value={question}
        onChange={(e) => setQuestion(e.target.value)}
        style={{
          width: "100%",
          padding: 18,
          fontSize: 16,
          borderRadius: 12,
          border: "2px solid #d1d5db",
          outline: "none",
          resize: "vertical",
          boxSizing: "border-box",
        }}
      />

      <button
        onClick={handleSearch}
        disabled={loading}
        style={{
          marginTop: 20,
          background: loading ? "#94a3b8" : "#2563eb",
          color: "white",
          border: "none",
          padding: "12px 30px",
          borderRadius: 10,
          fontSize: 16,
          cursor: loading ? "not-allowed" : "pointer",
          fontWeight: "bold",
        }}
      >
        {loading ? "Searching..." : "Search"}
      </button>
    </div>
  );
}

export default QueryPanel;