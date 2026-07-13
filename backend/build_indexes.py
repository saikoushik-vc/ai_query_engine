import aerospike

try:
    client = aerospike.client({'hosts': [('127.0.0.1', 3000)]}).connect()
    print("Connected to Aerospike!")

    # Drop existing indexes first so this script is safely re-runnable
    # after a reseed, without needing to remember whether they already
    # exist.
    for idx_name in ("idx_emp_join_date", "idx_emp_salary"):
        try:
            client.index_remove('test', idx_name)
            print(f"🗑️  Removed existing index: {idx_name}")
        except aerospike.exception.IndexNotFound:
            pass

    client.index_integer_create('test', 'employees', 'join_date', 'idx_emp_join_date')
    print("✅ Created Secondary Index for: join_date")

    client.index_integer_create('test', 'employees', 'salary', 'idx_emp_salary')
    print("✅ Created Secondary Index for: salary")

except Exception as e:
    print(f"❌ An error occurred: {e}")
finally:
    client.close()