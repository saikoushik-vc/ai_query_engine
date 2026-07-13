# Architecture

## Request Flow

```text
                 React Frontend
                        │
                     Axios API
                        │
                  FastAPI Backend
                        │
          ┌─────────────┼─────────────┐
          │              │             │
      OpenAI API    Redis Cache   Aerospike DB
          │        (salary/date    (source of
    AI Query          ZSETs,        truth, all
    Planning        O(log n)         records,
                    top-N reads)    indexed scans)
```

## Query Routing Logic

1. **AI Planner** (OpenAI `gpt-4o-mini`) converts the natural language question into a strict, Pydantic-validated `StructuredQuery` — never allowed to touch the database directly.
2. **Redis fast path**: if the query has no filters and no keyword search, and asks for MAX/MIN or a plain sort on `salary`/`join_date`, it's answered directly from a Redis sorted set — O(log n), no full scan.
3. **Aerospike fallback**: everything else (filtered queries, keyword search, SUM/AVG/COUNT, projections) goes through Aerospike, using secondary-index predicates and server-side expressions to minimize the scan surface.
4. **Conditional summarization**: a second OpenAI call turns the结果 into a natural-language sentence, skippable via `output_format: raw_data` for latency-sensitive callers.

Every response includes an `explainability` block (execution strategy + `cache_hit` flag) and per-stage `timing_metrics`, making the routing decision visible end-to-end.