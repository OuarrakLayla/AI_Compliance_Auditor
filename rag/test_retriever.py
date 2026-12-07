from retriever import search_regulations

question = "Quelles sont les obligations du RGPD concernant les données personnelles ?"

print("Question :", question)
print("\nRecherche dans la base réglementaire...\n")

passages = search_regulations(question, k=3)

for i, passage in enumerate(passages, start=1):
    print(f"--- Passage {i} ---")
    print("Source :", passage["source"])
    print("Page :", passage["page"])
    print("Contenu :", passage["content"][:500])
    print("-" * 50)