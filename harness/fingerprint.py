"""
harness/fingerprint.py — L'EMPREINTE D'UN RUN.

Un hash unique de tout ce qui entre dans l'agent : donnees, version des
prompts, modele, version du moteur. Deux runs avec la meme empreinte DOIVENT
produire le meme resultat. Si l'empreinte change, on sait mecaniquement
que "quelque chose" a change — et le diff des inputs dit quoi.
"""
import hashlib
import json


def fingerprint(donnees: dict) -> str:
    """Hash canonique : tri des cles + encodage UTF-8 -> SHA-256 (16 premiers caracteres)."""
    canonique = json.dumps(donnees, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(canonique.encode("utf-8")).hexdigest()[:16]