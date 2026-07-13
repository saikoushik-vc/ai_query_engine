function Navbar() {
  return (
    <header
      style={{
        background:"linear-gradient(135deg,#0f172a,#1d4ed8)",
        color: "white",
        padding: "20px",
        borderRadius: "10px",
        marginBottom: "20px",
        padding:"35px",

borderRadius:"16px",

boxShadow:"0 12px 30px rgba(0,0,0,.15)"
        
      }}
    >
      <h1>AI Query Engine</h1>
      <p>Natural Language → Aerospike → AI Answer</p>
    </header>
  );
}

export default Navbar;