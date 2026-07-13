import aerospike

try:
    # Connect to the local Docker database
    client = aerospike.client({'hosts': [('127.0.0.1', 3000)]}).connect()
    print("Connected to Aerospike!")
    
    # 1. Create an index on the 'join_date' field
    client.index_integer_create('test', 'employees', 'join_date', 'idx_emp_join_date')
    print("✅ Created Secondary Index for: join_date")
    
    # 2. Create an index on the 'salary' field
    client.index_integer_create('test', 'employees', 'salary', 'idx_emp_salary')
    print("✅ Created Secondary Index for: salary")
    
except aerospike.exception.IndexFoundError:
    print("⚠️ Indexes already exist!")
except Exception as e:
    print(f"❌ An error occurred: {e}")
finally:
    client.close()