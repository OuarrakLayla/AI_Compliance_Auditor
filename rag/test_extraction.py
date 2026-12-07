
from pathlib import Path
from pypdf import PdfReader

# Dossier contenant les documents PDF
DOCUMENTS_DIR = Path("documents")

# Rechercher tous les PDF
pdf_files = list(DOCUMENTS_DIR.rglob("*.pdf"))

print("=" * 60)
print("TEST D'EXTRACTION DES DOCUMENTS PDF")
print("=" * 60)

for pdf_path in pdf_files:
    print(f"\nDocument : {pdf_path.name}")

    try:
        reader = PdfReader(str(pdf_path))

        total_pages = len(reader.pages)
        extracted_text = ""

        # Extraire le texte de chaque page
        for page in reader.pages:
            text = page.extract_text() or ""
            extracted_text += text + "\n"

        print(f"Nombre de pages : {total_pages}")
        print(f"Nombre de caractères : {len(extracted_text)}")

        if extracted_text.strip():
            print("Statut : Extraction réussie")
            print("Aperçu du texte :")
            print(extracted_text[:300])
        else:
            print("Statut : Aucun texte extrait")
            print("Attention : vérifier si le PDF est scanné.")

    except Exception as error:
        print(f"Erreur : {error}")

print("\n" + "=" * 60)
print("FIN DU TEST")
print("=" * 60)
