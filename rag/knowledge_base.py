
from pathlib import Path
from pypdf import PdfReader
from langchain_text_splitters import RecursiveCharacterTextSplitter

# Dossier contenant les documents réglementaires (chemin absolu : fonctionne quel que soit le dossier de lancement)
RACINE = Path(__file__).resolve().parent.parent
DOCUMENTS_DIR = RACINE / "documents"


def load_documents():
    """Lire les PDF et récupérer leur texte avec leurs sources."""

    documents = []

    pdf_files = list(DOCUMENTS_DIR.rglob("*.pdf"))

    for pdf_path in pdf_files:
        reader = PdfReader(str(pdf_path))

        for page_number, page in enumerate(reader.pages, start=1):
            text = page.extract_text() or ""

            if text.strip():
                documents.append({
                    "content": text,
                    "metadata": {
                        "source": pdf_path.name,
                        "page": page_number
                    }
                })

    return documents


def split_documents(documents):
    """Découper les textes en petits morceaux."""

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=1000,
        chunk_overlap=200
    )

    chunks = []

    for document in documents:
        parts = splitter.split_text(document["content"])

        for part in parts:
            chunks.append({
                "content": part,
                "metadata": document["metadata"]
            })

    return chunks


if __name__ == "__main__":

    print("Chargement des documents PDF...")

    documents = load_documents()

    print(f"Nombre de pages chargées : {len(documents)}")

    print("\nDécoupage des documents...")

    chunks = split_documents(documents)

    print(f"Nombre total de chunks : {len(chunks)}")

    print("\nExemple de chunk :")

    if chunks:
        print("Source :", chunks[0]["metadata"]["source"])
        print("Page :", chunks[0]["metadata"]["page"])
        print("Texte :", chunks[0]["content"][:300])

    print("\nPréparation terminée !")
