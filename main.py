import os
import time
import aerospike
from aerospike import predicates as p
from aerospike_helpers import expressions as exp
from fastapi import FastAPI
from pydantic import BaseModel, Field
from typing import List, Literal
from openai import OpenAI
from dotenv import load_dotenv

# 1. Load your .env file containing the OPENAI_API_KEY
load_dotenv()

app = FastAPI(title="AI Query Engine")

# Initialize OpenAI Client (automatically reads OPENAI_API_KEY from environment)
openai_client = OpenAI()

# 2. Connect to the local Aerospike Docker container
try:
    config = {'hosts': [('127.0.0.1', 3000)]}
    db_client = aerospike.client(config).connect()
    print("🚀 FastAPI successfully connected to Aerospike cluster!")
except Exception as e:
    print(f"❌ Aerospike connection failed: {e}")
    exit(1)

# 3. Define the deterministic JSON structure we want from the LLM
class FilterCondition(BaseModel):
    field: Literal["join_date", "salary"]
    operator: Literal["GT", "LT", "GE", "LE", "EQ"]
    value: int

class StructuredQuery(BaseModel):
    filters: List[FilterCondition]

class UserRequest(BaseModel):
    question: str

# 4. Bitwise limits for Aerospike integer queries
MAX_INT = (1 << 63) - 1
MIN_INT = -(1 << 63)

def get_aerospike_predicate(filter_cond: FilterCondition):
    """Converts the first LLM filter into an official Aerospike Secondary Index Predicate."""
    field = filter_cond.field
    val = filter_cond.value
    op = filter_cond.operator
    
    if op == "EQ":
        return p.equals(field, val)
    elif op == "GT":
        return p.between(field, val + 1, MAX_INT)
    elif op == "GE":
        return p.between(field, val, MAX_INT)
    elif op == "LT":
        return p.between(field, MIN_INT, val - 1)
    elif op == "LE":
        return p.between(field, MIN_INT, val)
    return None

def build_aerospike_expression(filters: List[FilterCondition]):
    """Compiles all filters into an Aerospike Filter Expression for multi-field filtering."""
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

# 5. The Core API Endpoint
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

    # --- STEP B: Optimized Database Retrieval ---
    db_start = time.time()
    query = db_client.query("test", "employees")
    
    # Apply a Primary Index Predicate using the first filter to isolate the data quickly
    if parsed_filters.filters:
        primary_filter = parsed_filters.filters[0]
        predicate = get_aerospike_predicate(primary_filter)
        if predicate:
            query.where(predicate)
            
    # Compile all filters into an expression policy to verify remaining bounds
    compiled_expr = build_aerospike_expression(parsed_filters.filters)
    
    retrieved_records = []
    def callback(record):
        retrieved_records.append(record[2])
        
    if compiled_expr:
        query.foreach(callback, policy={'expressions': compiled_expr})
    else:
        query.foreach(callback)
    
    db_time_ms = (time.time() - db_start) * 1000
    total_time_ms = (time.time() - total_start) * 1000

    # --- FINAL OUTPUT ---
    return {
        "user_question": request.question,
        "structured_query": parsed_filters.dict(),
        "total_matching_records": len(retrieved_records),
        "results": retrieved_records[:50],  # Limit layout to 50 records to prevent browser hang
        "timing_metrics": {
            "query_parse_time_ms": round(query_time_ms, 2),
            "db_retrieval_time_ms": round(db_time_ms, 2),
            "total_pipeline_time_ms": round(total_time_ms, 2)
        }
    }