import os
import time
import datetime
import aerospike
from aerospike import predicates as p
from aerospike_helpers import expressions as exp
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field, field_validator
from typing import List, Literal, Any, Optional
from openai import AsyncOpenAI
from dotenv import load_dotenv
from fastapi.middleware.cors import CORSMiddleware
from starlette.concurrency import run_in_threadpool

load_dotenv()
app = FastAPI(title="AI Query Engine - Final Edition")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
    "http://localhost:5173",
],  
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Initialize AsyncOpenAI
openai_client = AsyncOpenAI()

# Connect to Database
try:
    config = {'hosts': [('127.0.0.1', 3000)]}
    db_client = aerospike.client(config).connect()
    print("🚀 FastAPI successfully connected to Aerospike cluster!")
except Exception as e:
    print(f"❌ Aerospike connection failed: {e}")
    exit(1)

# ==========================================
# ENTERPRISE GUARDRAILS & RICH DSL
# ==========================================
class FilterCondition(BaseModel):
    field: Literal["join_date", "salary", "name"]
    operator: Literal["GT", "LT", "GE", "LE", "EQ"]
    value: int | str

    @field_validator('value')
    @classmethod
    def validate_value(cls, v, info):
        field_name = info.data.get('field')
        if field_name == 'salary' and isinstance(v, int) and v < 0:
            raise ValueError("Guardrail triggered: Salary cannot be negative.")
        return v

class Aggregation(BaseModel):
    function: Literal["MAX", "MIN", "AVG", "COUNT", "SUM"]
    field: Literal["join_date", "salary"]

class StructuredQuery(BaseModel):
    keyword_search: Optional[str] = Field(default=None, description="Any random text, names, or roles.")
    filters: List[FilterCondition] = Field(default_factory=list)
    sort_by: Literal["join_date", "salary", "name"] | None = Field(default=None)
    sort_order: Literal["ASC", "DESC"] | None = Field(default=None)
    limit: int = Field(default=20, description="Number of records to return")
    offset: int = Field(default=0, description="Pagination offset")
    aggregation: Optional[Aggregation] = Field(default=None)
    projection: List[str] = Field(default_factory=list)

class UserRequest(BaseModel):
    question: str
    # NEW: The UI Toggle parameter!
    output_format: Literal["natural_language", "raw_data"] = Field(
        default="natural_language",
        description="Toggle to 'raw_data' to skip the AI summary and get pure JSON/SQL-style output faster."
    )

# ==========================================
# DATABASE HELPER FUNCTIONS
# ==========================================
MAX_INT = (1 << 63) - 1
MIN_INT = -(1 << 63)

def get_aerospike_predicate(filter_cond: FilterCondition):
    field = filter_cond.field
    val = filter_cond.value
    if isinstance(val, int):
        if filter_cond.operator == "EQ": return p.equals(field, val)
        elif filter_cond.operator == "GT": return p.between(field, val + 1, MAX_INT)
        elif filter_cond.operator == "GE": return p.between(field, val, MAX_INT)
        elif filter_cond.operator == "LT": return p.between(field, MIN_INT, val - 1)
        elif filter_cond.operator == "LE": return p.between(field, MIN_INT, val)
    return None

def build_aerospike_expression(filters: List[FilterCondition]):
    conditions = []
    for f in filters:
        if isinstance(f.value, int):
            bin_expr = exp.IntBin(f.field)
            if f.operator == "GT": conditions.append(exp.GT(bin_expr, f.value))
            elif f.operator == "LT": conditions.append(exp.LT(bin_expr, f.value))
            elif f.operator == "GE": conditions.append(exp.GE(bin_expr, f.value))
            elif f.operator == "LE": conditions.append(exp.LE(bin_expr, f.value))
            elif f.operator == "EQ": conditions.append(exp.EQ(bin_expr, f.value))
        
    if len(conditions) == 1: return conditions[0].compile()
    elif len(conditions) > 1: return exp.And(*conditions).compile()
    return None

def fetch_from_aerospike(parsed_query: StructuredQuery):
    query = db_client.query("test", "employees")
    if parsed_query.filters:
        predicate = get_aerospike_predicate(parsed_query.filters[0])
        if predicate: query.where(predicate)
            
    compiled_expr = build_aerospike_expression(parsed_query.filters)
    
    retrieved_records = []
    def callback(record): retrieved_records.append(record[2])
        
    if compiled_expr: query.foreach(callback, policy={'expressions': compiled_expr})
    else: query.foreach(callback)
        
    return retrieved_records

# ==========================================
# ASYNCHRONOUS API & PIPELINE
# ==========================================
@app.post("/query")
async def execute_pipeline(request: UserRequest):
    total_start = time.time()
    
    # --- STEP 1: AI Parsing ---
    llm_start = time.time()
    current_year = datetime.datetime.now().year
    current_date = datetime.datetime.now().strftime("%Y%m%d")
    
    system_prompt = (
        f"You are a strict Query Planner. The current year is {current_year} and today's date is {current_date}. "
        "Convert the user question into a structured JSON query object. "
        "If the user asks for a specific name, role, or generic text, put that into 'keyword_search'. "
        "Dates are YYYYMMDD integers. Salaries are plain INR integers. "
        "Use 'projection' if the user only asks for specific fields (like names). "
        "Use 'aggregation' for math (MAX, MIN, AVG, SUM, COUNT)."
    )
    
    try:
        completion = await openai_client.beta.chat.completions.parse(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": request.question}
            ],
            response_format=StructuredQuery
        )
        parsed_query = completion.choices[0].message.parsed
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"AI Parsing Error: {str(e)}")
        
    query_time_ms = (time.time() - llm_start) * 1000

    # --- STEP 2: Database Retrieval ---
    db_start = time.time()
    retrieved_records = await run_in_threadpool(fetch_from_aerospike, parsed_query)
    db_time_ms = (time.time() - db_start) * 1000
    records_scanned = len(retrieved_records)

    # --- STEP 3: Python Data Processing ---
    planner_start = time.time()
    final_results: Any = []
    
    if parsed_query.keyword_search:
        search_term = parsed_query.keyword_search.lower()
        retrieved_records = [
            rec for rec in retrieved_records 
            if any(search_term in str(val).lower() for val in rec.values())
        ]
        execution_strategy = f"DB filtered {records_scanned} records. Python applied keyword search for '{search_term}'."
    else:
        execution_strategy = f"DB filtered {records_scanned} records."

    if parsed_query.aggregation:
        agg = parsed_query.aggregation
        field = agg.field
        func = agg.function
        valid_records = [r for r in retrieved_records if field in r and isinstance(r[field], (int, float))]
        
        if func == "COUNT": final_results = {"COUNT": len(retrieved_records)}
        elif not valid_records: final_results = {func: None}
        elif func == "MAX": final_results = {func: max(r[field] for r in valid_records)}
        elif func == "MIN": final_results = {func: min(r[field] for r in valid_records)}
        elif func == "SUM": final_results = {func: sum(r[field] for r in valid_records)}
        elif func == "AVG": final_results = {func: round(sum(r[field] for r in valid_records) / len(valid_records), 2)}
        execution_strategy += f" Python performed {func} aggregation."
    else:
        if parsed_query.sort_by:
            reverse = True if parsed_query.sort_order == "DESC" else False
            retrieved_records.sort(key=lambda x: x.get(parsed_query.sort_by, 0), reverse=reverse)
            
        offset = parsed_query.offset
        limit = parsed_query.limit
        paginated_records = retrieved_records[offset : offset + limit]
        
        if parsed_query.projection:
            proj = parsed_query.projection
            final_results = [{k: v for k, v in r.items() if k in proj} for r in paginated_records]
            execution_strategy += f" Python applied sorting, limit {limit}, and projection."
        else:
            final_results = paginated_records
            execution_strategy += f" Python applied sorting and limit {limit}."
            
    planner_time_ms = (time.time() - planner_start) * 1000

    # --- STEP 4: Conditional NLG (The UI Toggle) ---
    summary_start = time.time()
    ai_message = None
    
    if request.output_format == "natural_language":
        try:
            summary_prompt = (
                f"The user asked: '{request.question}'. "
                f"The system returned this data: {final_results}. "
                "Write a brief, friendly 1-2 sentence answer to the user based ONLY on this data. "
                "Format currencies nicely."
            )
            summary_response = await openai_client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[{"role": "user", "content": summary_prompt}]
            )
            ai_message = summary_response.choices[0].message.content
        except Exception:
            ai_message = "Here are the results you requested."
            
    summary_time_ms = (time.time() - summary_start) * 1000
    total_time_ms = (time.time() - total_start) * 1000

    # --- FINAL OUTPUT ---
    return {
        "answer": ai_message,  # Will be null if raw_data was requested
        "data": final_results, # The structured JSON / "SQL output"
        "explainability": {
            "translated_query": parsed_query.dict(),
            "execution_strategy": execution_strategy
        },
        "timing_metrics": {
            "parse_time_ms": round(query_time_ms, 2),
            "db_time_ms": round(db_time_ms, 2),
            "python_time_ms": round(planner_time_ms, 2),
            "summary_time_ms": round(summary_time_ms, 2) if request.output_format == "natural_language" else 0,
            "total_ms": round(total_time_ms, 2)
        }
    }