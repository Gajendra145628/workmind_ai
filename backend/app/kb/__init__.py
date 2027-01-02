"""Knowledge-base building blocks: parsing, chunking, embeddings, vector index, file storage.

Every third-party library (pypdf, python-docx, sentence-transformers, faiss) is used only inside
this package, behind small interfaces, so services never depend on a vendor API directly.
"""
