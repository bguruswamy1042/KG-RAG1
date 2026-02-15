from neo4j import GraphDatabase
import ssl

# Disable SSL certificate verification
ssl_context = ssl.create_default_context()
ssl_context.check_hostname = False
ssl_context.verify_mode = ssl.CERT_NONE

try:
    driver = GraphDatabase.driver(
        NEO4J_URI,  # keep bolt+s://
        auth=(NEO4J_USERNAME, NEO4J_PASSWORD),
        ssl_context=ssl_context
    )

    with driver.session(database="neo4j") as session:
        session.run("RETURN 1").consume()

    print("✅ Neo4j Aura connection successful\n")

except Exception as e:
    print("❌ Neo4j connection failed:", e)
    raise SystemExit(1)
