import time
import aerospike
from aerospike_helpers import expressions as exp
from fastapi import FastAPI
from pydantic import BaseModel, Field
from typing import List, Literal
from openai import OpenAI
from dotenv import load_dotenv

# 1. Load your .env file
load_dotenv()

app = FastAPI(title="AI Query Engine")
openai_client = OpenAI() # Automatically uses OPENAI_API_KEY from .env

# Connect to Database
try:
    db_client = aerospike.client({'hosts': [('127.0.0.1', 3000)]}).connect()
except Exception as e:
    print(f"Aerospike connection failed: {e}")
    exit(1)

# 2. Define the exact JSON structure we want the LLM to output
class FilterCondition(BaseModel):
    field: Literal["join_date", "salary"]
    operator: Literal["GT", "LT", "GE", "LE", "EQ"]
    value: int

class StructuredQuery(BaseModel):
    filters: List[FilterCondition]

class UserRequest(BaseModel):
    question: str

# Helper: Converts LLM JSON into Aerospike Database Logic
def build_aerospike_expression(filters: List[FilterCondition]):
    conditions = []
    for f in filters:
        bin_expr = exp.IntBin(f.field)
        val = f.value
        if f.operator == "GT": conditions.append(exp.GT(bin_expr, val))
        elif f.operator == "LT": conditions.append(exp.LT(bin_expr, val))
        elif f.operator == "GE": conditions.append(exp.GE(bin_expr, val))
        elif f.operator == "LE": conditions.append(exp.LE(bin_expr, val))
        elif f.operator == "EQ": conditions.append(exp.EQ(bin_expr, val))
        
    if len(conditions) == 1:
        return conditions[0].compile()
    elif len(conditions) > 1:
        return exp.And(*conditions).compile()
    return None

# 3. The Core API Endpoint
@app.post("/query")
def execute_pipeline(request: UserRequest):
    total_start = time.time()
    
    # --- STEP A: LLM Parsing ---
    llm_start = time.time()
    system_prompt = (
        "Convert the user question into database filters. "
        "Dates are YYYYMMDD integers (e.g., 'after 2023' means GT 20231231). "
        "Salaries are plain INR integers (e.g., '18 LPA' means 1800000)."
    )
    
    completion = openai_client.beta.chat.completions.parse(
        model="gpt-4o-mini",
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": request.question}
        ],
        response_format=StructuredQuery
    )
    parsed_filters = completion.choices[0].message.parsed
    query_time_ms = (time.time() - llm_start) * 1000

    # --- STEP B: Database Retrieval ---
    db_start = time.time()
    compiled_expr = build_aerospike_expression(parsed_filters.filters)
    
    # We query the 'test' namespace and 'employees' set
    query = db_client.query("test", "employees")
    
    retrieved_records = []
    def callback(record):
        # record format is (key, meta, bins). We only want the bins (the actual data).
        retrieved_records.append(record[2])
        
    # Apply our dynamic LLM expressions to the database scan
    if compiled_expr:
        query.foreach(callback, policy={'expressions': compiled_expr})
    
    db_time_ms = (time.time() - db_start) * 1000

    # --- STEP C: LLM Answer Formatting ---
    # We only send a small sample of records to the LLM so we don't blow up the context window
    sample_size = min(len(retrieved_records), 5)
    sample_records = retrieved_records[:sample_size]
    
    format_prompt = f"User asked: '{request.question}'. The database found {len(retrieved_records)} total matching records. Here is a sample of {sample_size} records: {sample_records}. Formulate a concise, professional summary answer."
    
    format_completion = openai_client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[{"role": "system", "content": format_prompt}]
    )
    final_answer = format_completion.choices[0].message.content

    total_time_ms = (time.time() - total_start) * 1000

    # --- FINAL OUTPUT ---
    return {
        "user_question": request.question,
        "answer": final_answer,
        "total_matching_records": len(retrieved_records),
        "timing_metrics": {
            "query_parse_time_ms": round(query_time_ms, 2),
            "db_retrieval_time_ms": round(db_time_ms, 2),
            "total_pipeline_time_ms": round(total_time_ms, 2)
        }
    }