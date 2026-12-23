"""Parle JSON-RPC brut au serveur MCP : on voit le protocole vivant."""
import json
import subprocess
import sys

p = subprocess.Popen(
    [sys.executable, "harness/mcp_server.py"],
    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
    text=True, encoding="utf-8")


def envoyer(message):
    """Requete JSON-RPC : on ecrit une ligne et on lit la reponse."""
    p.stdin.write(json.dumps(message) + "\n")
    p.stdin.flush()
    ligne = p.stdout.readline()
    return json.loads(ligne)


def notifier(message):
    """Notification JSON-RPC (pas de champ 'id') : le serveur ne repond pas,
    donc on ne lit RIEN (sinon le script attend pour toujours)."""
    p.stdin.write(json.dumps(message) + "\n")
    p.stdin.flush()


print("1. HANDSHAKE :")
print(envoyer({
    "jsonrpc": "2.0", "id": 1, "method": "initialize",
    "params": {"protocolVersion": "2025-06-18",
               "capabilities": {},
               "clientInfo": {"name": "test-brut", "version": "1.0"}}}))

notifier({"jsonrpc": "2.0", "method": "notifications/initialized"})

print("\n2. LISTE DES OUTILS :")
print(envoyer({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}))

print("\n3. APPEL D'UN OUTIL :")
print(envoyer({
    "jsonrpc": "2.0", "id": 3, "method": "tools/call",
    "params": {"name": "calculer_residu",
               "arguments": {"bvps": 7.867, "roe": 0.1306,
                             "rf": 0.03, "beta": 1.1,
                             "erp": 0.05, "g": 0.02}}}))

p.terminate()