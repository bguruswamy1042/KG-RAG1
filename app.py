import os
import json
from dotenv import load_dotenv
from openai import OpenAI
from neo4j import GraphDatabase

# ─────────────────────────────────────────────
# LOAD ENV
# ─────────────────────────────────────────────
load_dotenv()

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
NEO4J_URI = os.getenv("NEO4J_URI")
NEO4J_USERNAME = os.getenv("NEO4J_USERNAME")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD")

if not all([OPENAI_API_KEY, NEO4J_URI, NEO4J_USERNAME, NEO4J_PASSWORD]):
    raise ValueError("❌ Missing environment variables")

print("🔌 Connecting to:", NEO4J_URI)

# ─────────────────────────────────────────────
# CONNECT TO NEO4J (NO SSL CONFIG)
# ─────────────────────────────────────────────
try:
    driver = GraphDatabase.driver(
        NEO4J_URI,
        auth=(NEO4J_USERNAME, NEO4J_PASSWORD)
    )

    # Simple test query
    with driver.session(database="neo4j") as session:
        result = session.run("RETURN 1 AS test")
        print("Test result:", result.single()["test"])

    print("✅ Neo4j connection successful\n")

except Exception as e:
    print("❌ Neo4j connection failed:", e)
    raise SystemExit(1)

# ─────────────────────────────────────────────
# INIT OPENAI
# ─────────────────────────────────────────────
ai = OpenAI(api_key=OPENAI_API_KEY)

# ─────────────────────────────────────────────
# LOAD FAQ FILE
# ─────────────────────────────────────────────
def load_faq(path="faq.txt"):
    with open(path, encoding="utf-8") as f:
        text = f.read()
    chunks = [c.strip() for c in text.split("\n\n") if c.strip()]
    print(f"📄 Loaded {len(chunks)} chunks")
    return chunks

# ─────────────────────────────────────────────
# EXTRACT ENTITIES
# ─────────────────────────────────────────────
def extract(chunk):

    prompt = f"""
Extract entities and relationships.

Return STRICT JSON:
{{
 "entities":[{{"name":"AI","type":"CONCEPT"}}],
 "relations":[{{"source":"ML","relation":"SUBSET_OF","target":"AI"}}]
}}

Text:
{chunk}
"""

    try:
        res = ai.chat.completions.create(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": prompt}],
            temperature=0
        )

        content = res.choices[0].message.content.strip()

        if "```" in content:
            content = content.split("```")[1].replace("json", "").strip()

        return json.loads(content)

    except Exception as e:
        print("⚠ Extraction failed:", e)
        return {"entities": [], "relations": []}

# ─────────────────────────────────────────────
# STORE GRAPH
# ─────────────────────────────────────────────
def store(entities, relations):

    with driver.session(database="neo4j") as session:

        session.run("MATCH (n) DETACH DELETE n")

        for e in entities:
            session.run(
                "MERGE (n:Entity {name:$name}) SET n.type=$type",
                name=e["name"],
                type=e["type"]
            )

        for r in relations:
            session.run(
                """
                MATCH (a:Entity {name:$src})
                MATCH (b:Entity {name:$tgt})
                MERGE (a)-[:RELATES {type:$rel}]->(b)
                """,
                src=r["source"],
                tgt=r["target"],
                rel=r["relation"]
            )

    print(f"💾 Stored {len(entities)} entities & {len(relations)} relations")

# ─────────────────────────────────────────────
# SEARCH GRAPH
# ─────────────────────────────────────────────
def search_graph(question):

    res = ai.chat.completions.create(
        model="gpt-4o-mini",
        messages=[{
            "role": "user",
            "content": f'Extract keywords as JSON array: "{question}"'
        }],
        temperature=0
    )

    content = res.choices[0].message.content.strip()

    if "```" in content:
        content = content.split("```")[1].replace("json", "").strip()

    keywords = json.loads(content)
    results = []

    with driver.session(database="neo4j") as session:
        for kw in keywords:
            records = session.run(
                """
                MATCH (n:Entity)
                WHERE toLower(n.name) CONTAINS toLower($kw)
                OPTIONAL MATCH (n)-[r:RELATES]->(m)
                RETURN n.name AS name,
                       n.type AS type,
                       collect({rel:r.type, target:m.name}) AS relations
                """,
                kw=kw
            )

            for rec in records:
                d = rec.data()
                info = f"{d['name']} ({d['type']})"

                for r in d["relations"]:
                    if r["target"]:
                        info += f"\n  → {d['name']} --{r['rel']}--> {r['target']}"

                results.append(info)

    return "\n\n".join(results) if results else "No info found."

# ─────────────────────────────────────────────
# ASK QUESTION
# ─────────────────────────────────────────────
def ask(question):

    context = search_graph(question)

    res = ai.chat.completions.create(
        model="gpt-4o-mini",
        messages=[
            {"role": "system", "content": "Answer ONLY from context."},
            {"role": "user", "content": f"Context:\n{context}\n\nQuestion: {question}"}
        ],
        temperature=0.3
    )

    return res.choices[0].message.content

# ─────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────
if __name__ == "__main__":

    print("🚀 Building Knowledge Graph...\n")

    chunks = load_faq()

    all_entities, all_relations = [], []
    seen_e, seen_r = set(), set()

    for i, chunk in enumerate(chunks):
        print(f"🧠 Processing chunk {i+1}/{len(chunks)}")

        data = extract(chunk)

        for e in data["entities"]:
            if e["name"] not in seen_e:
                seen_e.add(e["name"])
                all_entities.append(e)

        for r in data["relations"]:
            key = (r["source"], r["relation"], r["target"])
            if key not in seen_r:
                seen_r.add(key)
                all_relations.append(r)

    store(all_entities, all_relations)

    print("\n✅ Knowledge Graph Ready!")
    print("💬 Ask questions (type 'quit')\n")

    while True:
        q = input("❓ Question: ").strip()
        if q.lower() in ("quit", "exit", "q"):
            break
        if q:
            print("\n💡", ask(q), "\n")

    driver.close()
