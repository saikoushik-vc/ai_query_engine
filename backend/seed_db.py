import random
import time
import datetime
import aerospike
import redis
from concurrent.futures import ThreadPoolExecutor

# ==========================================
# CONNECTIONS
# ==========================================
try:
    client = aerospike.client({'hosts': [('127.0.0.1', 3000)]}).connect()
except Exception as e:
    print(f"Failed to connect to Aerospike: {e}")
    exit()

try:
    r = redis.Redis(host='127.0.0.1', port=6379, db=0, decode_responses=True)
    r.ping()
except Exception as e:
    print(f"Failed to connect to Redis: {e}")
    exit()

# Sorted-set keys used for O(log n) top-N lookups instead of full Aerospike scans.
SALARY_ZSET = "idx:salary"
JOIN_DATE_ZSET = "idx:join_date"

# ==========================================
# VALID DATE GENERATION
# ==========================================
START_DATE = datetime.date(2018, 1, 1)
END_DATE = datetime.date(2024, 12, 31)
DATE_RANGE_DAYS = (END_DATE - START_DATE).days


def random_valid_join_date() -> int:
    offset = random.randint(0, DATE_RANGE_DAYS)
    d = START_DATE + datetime.timedelta(days=offset)
    return int(d.strftime("%Y%m%d"))


def insert_batch(start_id, end_id):
    # Each thread gets its own Redis pipeline -- batching ZADD calls
    # instead of one round-trip per record cuts Redis overhead drastically
    # at 1M records.
    pipe = r.pipeline(transaction=False)
    pipe_count = 0

    for i in range(start_id, end_id):
        key = ('test', 'employees', i)
        salary = random.randint(500000, 3500000)
        join_date = random_valid_join_date()
        emp = {
            "emp_id": i,
            "name": f"Employee_{i}",
            "join_date": join_date,
            "salary": salary,
        }
        client.put(key, emp)

        # member = emp_id (as string), score = salary / join_date.
        # We store emp_id as the member so ZRANGE gives us back the id,
        # and a separate Aerospike get() fetches the full record for
        # display -- keeps Redis lean (just an index) instead of
        # duplicating full employee data into Redis too.
        pipe.zadd(SALARY_ZSET, {str(i): salary})
        pipe.zadd(JOIN_DATE_ZSET, {str(i): join_date})
        pipe_count += 1

        if pipe_count >= 5000:
            pipe.execute()
            pipe = r.pipeline(transaction=False)
            pipe_count = 0

    if pipe_count > 0:
        pipe.execute()


def truncate_set():
    print("Truncating existing 'test.employees' set in Aerospike...")
    client.truncate('test', 'employees', 0)
    time.sleep(2)
    print("Aerospike truncate complete.")

    print("Clearing existing Redis sorted-set indexes...")
    r.delete(SALARY_ZSET, JOIN_DATE_ZSET)
    print("Redis clear complete.")


if __name__ == "__main__":
    TOTAL_RECORDS = 1_000_000
    BATCH_SIZE = 10_000

    truncate_set()

    print(f"Starting multi-threaded insertion of {TOTAL_RECORDS:,} records (Aerospike + Redis)...")
    start_time = time.time()

    with ThreadPoolExecutor(max_workers=20) as executor:
        futures = []
        for i in range(1, TOTAL_RECORDS + 1, BATCH_SIZE):
            futures.append(executor.submit(insert_batch, i, i + BATCH_SIZE))
        for f in futures:
            f.result()

    print(f"Success! Inserted {TOTAL_RECORDS:,} records in {time.time() - start_time:.2f} seconds.")

    # Sanity checks
    print("\nSanity check on 5 random records (dates)...")
    for i in random.sample(range(1, TOTAL_RECORDS + 1), 5):
        _, _, rec = client.get(('test', 'employees', i))
        jd = str(rec['join_date'])
        try:
            datetime.datetime.strptime(jd, "%Y%m%d")
            status = "OK"
        except ValueError:
            status = "INVALID"
        print(f"  Employee_{i}: join_date={jd} -> {status}")

    print("\nSanity check on Redis sorted set (top 3 salaries)...")
    top3 = r.zrevrange(SALARY_ZSET, 0, 2, withscores=True)
    for emp_id, score in top3:
        print(f"  Employee_{emp_id}: salary={int(score)}")

    print(f"\nRedis ZSET sizes -> salary: {r.zcard(SALARY_ZSET):,}, join_date: {r.zcard(JOIN_DATE_ZSET):,}")

    client.close()