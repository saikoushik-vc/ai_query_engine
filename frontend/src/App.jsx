import { useState } from "react";
import Navbar from "./components/Navbar";
import QueryPanel from "./components/QueryPanel";
import AnswerCard from "./components/AnswerCard";
import CacheBadge from "./components/CacheBadge";
import MetricsPanel from "./components/MetricsPanel";
import ResultsTable from "./components/ResultsTable";
import HistoryPanel from "./components/HistoryPanel";

function App() {
  const [response, setResponse] = useState(null);

  return (
    <div
      style={{
        minHeight: "100vh",
        background: "#f4f7fb",
        padding: "40px",
      }}
    >
      <div
        style={{
          maxWidth: "1200px",
          margin: "0 auto",
        }}
      >
        <Navbar />

        <QueryPanel setResponse={setResponse} />

        <AnswerCard response={response} />

        <CacheBadge response={response} />

        <MetricsPanel response={response} />

        <ResultsTable response={response} />

        <HistoryPanel />
      </div>
    </div>
  );
}

export default App;