import aerospike
import random
import time
from concurrent.futures import ThreadPoolExecutor

# Connect to the local Docker database
try:
    client = aerospike.client({'hosts': [('127.0.0.1', 3000)]}).connect()
except Exception as e:
    print(f"Failed to connect: {e}")
    exit()

def insert_batch(start_id, end_id):
    for i in range(start_id, end_id):
        key = ('test', 'employees', i)
        emp = {
            "emp_id": i,
            "name": f"Employee_{i}",
            # Random dates between 2018 and 2024 (YYYYMMDD)
            "join_date": random.randint(20180101, 20241231),
            # Random salaries between 5 Lakhs and 35 Lakhs
            "salary": random.randint(500000, 3500000)
        }
        client.put(key, emp)

TOTAL_RECORDS = 1000000
BATCH_SIZE = 10000

print(f"Starting multi-threaded insertion of {TOTAL_RECORDS:,} records...")
start_time = time.time()

# 20 workers simultaneously pushing data to Aerospike
with ThreadPoolExecutor(max_workers=20) as executor:
    for i in range(1, TOTAL_RECORDS + 1, BATCH_SIZE):
        executor.submit(insert_batch, i, i + BATCH_SIZE)

print(f"Success! Inserted {TOTAL_RECORDS:,} records in {time.time() - start_time:.2f} seconds.")
client.close()