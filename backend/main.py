import os
import time
import datetime
import aerospike
import redis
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

# Connect to Aerospike (source of truth)
try:
    config = {'hosts': [('127.0.0.1', 3000)]}
    policies = {
        'read': {'total_timeout': 3000, 'socket_timeout': 2000},
        'query': {'total_timeout': 8000, 'socket_timeout': 4000},
    }
    config['policies'] = policies
    config['max_socket_idle'] = 60
    db_client = aerospike.client(config).connect()
    print("🚀 FastAPI successfully connected to Aerospike cluster!")
except Exception as e:
    print(f"❌ Aerospike connection failed: {e}")
    exit(1)

# Connect to Redis (hot-path sorted-set cache for salary / join_date)
try:
    redis_client = redis.Redis(host='127.0.0.1', port=6379, db=0, decode_responses=True)
    redis_client.ping()
    print("⚡ FastAPI successfully connected to Redis cache!")
except Exception as e:
    print(f"⚠️  Redis connection failed, falling back to Aerospike-only mode: {e}")
    redis_client = None

SALARY_ZSET = "idx:salary"
JOIN_DATE_ZSET = "idx:join_date"
ZSET_BY_FIELD = {"salary": SALARY_ZSET, "join_date": JOIN_DATE_ZSET}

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
    output_format: Literal["natural_language", "raw_data"] = Field(
        default="natural_language",
        description="Toggle to 'raw_data' to skip the AI summary and get pure JSON/SQL-style output faster."
    )

# ==========================================
# REDIS FAST PATH
# ==========================================
def _redis_eligible(parsed_query: StructuredQuery) -> Optional[str]:
    """
    Returns the field name ('salary' or 'join_date') if this query can be
    fully answered by the Redis sorted-set cache instead of an Aerospike
    scan, or None if it needs the normal DB path.

    Eligible cases:
      - No filters and no keyword_search (Redis has no way to filter by
        date range or text -- those still need Aerospike/expressions)
      - Either: an aggregation on MAX/MIN over salary or join_date,
        OR: a plain sort_by on salary/join_date with no aggregation
      - Field must be one we actually maintain a ZSET for
    """
    if parsed_query.filters or parsed_query.keyword_search:
        return None

    if parsed_query.aggregation:
        field = parsed_query.aggregation.field
        func = parsed_query.aggregation.function
        if field in ZSET_BY_FIELD and func in ("MAX", "MIN"):
            return field
        return None  # SUM/AVG/COUNT still need every matching record -> Aerospike

    if parsed_query.sort_by and parsed_query.sort_by in ZSET_BY_FIELD:
        return parsed_query.sort_by

    return None


def fetch_via_redis(parsed_query: StructuredQuery, field: str):
    """
    Answers MAX/MIN aggregations and plain top-N sort queries using the
    Redis sorted set, then hydrates the winning emp_id(s) back to full
    records via a single Aerospike batch_read. This turns an O(n) full
    scan + Python sort into an O(log n + k) ZSET range read, where k is
    the number of records actually needed (1 for MAX/MIN, `limit` for
    sorted lists).
    """
    zset_key = ZSET_BY_FIELD[field]

    if parsed_query.aggregation:
        func = parsed_query.aggregation.function
        if func == "MAX":
            result = redis_client.zrevrange(zset_key, 0, 0, withscores=True)
        else:  # MIN
            result = redis_client.zrange(zset_key, 0, 0, withscores=True)

        if not result:
            return {func: None}, []

        emp_id_str, score = result[0]
        emp_id = int(emp_id_str)
        record = _hydrate_one(emp_id)
        return {func: int(score)}, [record] if record else []

    # Plain sort_by (no aggregation) -- e.g. "top 50 lowest salary"
    reverse = parsed_query.sort_order == "DESC"
    offset = parsed_query.offset
    limit = parsed_query.limit

    if reverse:
        members = redis_client.zrevrange(zset_key, offset, offset + limit - 1)
    else:
        members = redis_client.zrange(zset_key, offset, offset + limit - 1)

    emp_ids = [int(m) for m in members]
    records = _hydrate_many(emp_ids)
    return None, records


def _hydrate_one(emp_id: int) -> Optional[dict]:
    try:
        _, _, rec = db_client.get(('test', 'employees', emp_id))
        return rec
    except Exception:
        return None


def _hydrate_many(emp_ids: List[int]) -> List[dict]:
    if not emp_ids:
        return []
    keys = [('test', 'employees', eid) for eid in emp_ids]
    results = db_client.batch_read(keys)
    # batch_read preserves order matching the input keys, so results
    # come back in the same rank order Redis gave us.
    records = []
    for res in results.batch_records:
        if res.record:
            records.append(res.record[2])
    return records


# ==========================================
# AEROSPIKE FALLBACK PATH (unchanged logic)
# ==========================================
MAX_INT = (1 << 63) - 1
MIN_INT = -(1 << 63)
INDEXED_FIELDS = {"join_date", "salary"}


def get_aerospike_predicate(filter_cond: FilterCondition):
    field = filter_cond.field
    val = filter_cond.value
    if field not in INDEXED_FIELDS or not isinstance(val, int):
        return None
    if filter_cond.operator == "EQ":
        return p.equals(field, val)
    elif filter_cond.operator == "GT":
        return p.between(field, val + 1, MAX_INT)
    elif filter_cond.operator == "GE":
        return p.between(field, val, MAX_INT)
    elif filter_cond.operator == "LT":
        return p.between(field, MIN_INT, val - 1)
    elif filter_cond.operator == "LE":
        return p.between(field, MIN_INT, val)
    return None


def build_aerospike_expression(filters: List[FilterCondition]):
    conditions = []
    for f in filters:
        if isinstance(f.value, int):
            bin_expr = exp.IntBin(f.field)
            if f.operator == "GT":
                conditions.append(exp.GT(bin_expr, f.value))
            elif f.operator == "LT":
                conditions.append(exp.LT(bin_expr, f.value))
            elif f.operator == "GE":
                conditions.append(exp.GE(bin_expr, f.value))
            elif f.operator == "LE":
                conditions.append(exp.LE(bin_expr, f.value))
            elif f.operator == "EQ":
                conditions.append(exp.EQ(bin_expr, f.value))

    if len(conditions) == 1:
        return conditions[0].compile()
    elif len(conditions) > 1:
        return exp.And(*conditions).compile()
    return None


def _pick_index_predicate(filters: List[FilterCondition]):
    for f in filters:
        pred = get_aerospike_predicate(f)
        if pred is not None:
            return pred
    return None


def _bins_needed(parsed_query: StructuredQuery) -> Optional[List[str]]:
    if parsed_query.aggregation:
        return [parsed_query.aggregation.field]

    if parsed_query.projection:
        bins = set(parsed_query.projection)
        if parsed_query.sort_by:
            bins.add(parsed_query.sort_by)
        if parsed_query.keyword_search:
            return None
        return list(bins)

    return None


def fetch_from_aerospike(parsed_query: StructuredQuery):
    query = db_client.query("test", "employees")

    predicate = _pick_index_predicate(parsed_query.filters)
    if predicate:
        query.where(predicate)

    compiled_expr = build_aerospike_expression(parsed_query.filters)

    bins = _bins_needed(parsed_query)
    if bins:
        query.select(*bins)

    retrieved_records = []

    def callback(record):
        retrieved_records.append(record[2])

    policy = {}
    if compiled_expr:
        policy['expressions'] = compiled_expr
    policy['total_timeout'] = 8000

    if policy:
        query.foreach(callback, policy=policy)
    else:
        query.foreach(callback)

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

    # --- STEP 2: Data Retrieval (Redis fast path, else Aerospike) ---
    db_start = time.time()

    redis_field = _redis_eligible(parsed_query) if redis_client else None
    used_redis = False
    final_results: Any = []
    execution_strategy = ""

    if redis_field:
        try:
            agg_result, records = await run_in_threadpool(fetch_via_redis, parsed_query, redis_field)
            used_redis = True
            db_time_ms = (time.time() - db_start) * 1000
            records_scanned = len(records)

            if agg_result is not None:
                final_results = agg_result
                execution_strategy = (
                    f"Redis ZSET lookup on '{redis_field}' "
                    f"({parsed_query.aggregation.function}), O(log n) -- no Aerospike scan."
                )
            else:
                final_results = records
                execution_strategy = (
                    f"Redis ZSET range lookup on '{redis_field}' (top {parsed_query.limit}), "
                    f"O(log n + k) -- no Aerospike scan."
                )
        except Exception as e:
            print(f"⚠️  Redis fast path failed, falling back to Aerospike: {e}")
            used_redis = False

    if not used_redis:
        retrieved_records = await run_in_threadpool(fetch_from_aerospike, parsed_query)
        db_time_ms = (time.time() - db_start) * 1000
        records_scanned = len(retrieved_records)

        # --- Python Data Processing (only needed on the Aerospike path) ---
        planner_start = time.time()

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

            if func == "COUNT":
                final_results = {"COUNT": len(retrieved_records)}
            else:
                count = 0
                total = 0
                best = None
                for rec in retrieved_records:
                    v = rec.get(field)
                    if not isinstance(v, (int, float)):
                        continue
                    count += 1
                    total += v
                    if func == "MAX" and (best is None or v > best):
                        best = v
                    elif func == "MIN" and (best is None or v < best):
                        best = v

                if count == 0:
                    final_results = {func: None}
                elif func in ("MAX", "MIN"):
                    final_results = {func: best}
                elif func == "SUM":
                    final_results = {func: total}
                elif func == "AVG":
                    final_results = {func: round(total / count, 2)}

            execution_strategy += f" Python performed {func} aggregation."
        else:
            if parsed_query.sort_by:
                reverse = True if parsed_query.sort_order == "DESC" else False
                retrieved_records.sort(key=lambda x: x.get(parsed_query.sort_by, 0), reverse=reverse)

            offset = parsed_query.offset
            limit = parsed_query.limit
            paginated_records = retrieved_records[offset: offset + limit]

            if parsed_query.projection:
                proj = parsed_query.projection
                final_results = [{k: v for k, v in r.items() if k in proj} for r in paginated_records]
                execution_strategy += f" Python applied sorting, limit {limit}, and projection."
            else:
                final_results = paginated_records
                execution_strategy += f" Python applied sorting and limit {limit}."

        planner_time_ms = (time.time() - planner_start) * 1000
    else:
        planner_time_ms = 0.0  # Redis path does no Python-side filtering/sorting

    # --- STEP 3: Conditional NLG (The UI Toggle) ---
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

    # --- FINAL OUTPUT (same shape as before, Redis path is invisible to the client) ---
    return {
        "answer": ai_message,
        "data": final_results,
        "explainability": {
            "translated_query": parsed_query.dict(),
            "execution_strategy": execution_strategy,
            "cache_hit": used_redis,
        },
        "timing_metrics": {
            "parse_time_ms": round(query_time_ms, 2),
            "db_time_ms": round(db_time_ms, 2),
            "python_time_ms": round(planner_time_ms, 2),
            "summary_time_ms": round(summary_time_ms, 2) if request.output_format == "natural_language" else 0,
            "total_ms": round(total_time_ms, 2)
        }
    }