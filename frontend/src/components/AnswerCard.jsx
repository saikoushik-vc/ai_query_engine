function AnswerCard({ response }) {
  return (
    <div style={{ border: "1px solid #ccc", padding: 20, marginBottom: 20, background:"#fff"
, borderRadius:"16px", boxShadow:"0 12px 30px rgba(0,0,0,.15)" }}>
      <h2>✨ AI Answer</h2>

      <p>
        {response
          ? response.answer
          : "Ask a question to see the AI answer."}
      </p>
    </div>
  );
}

export default AnswerCard;