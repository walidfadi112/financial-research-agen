"""Teste le serveur MCP via le client officiel (gere le protocole)."""
import asyncio
import sys
import os

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


async def main():
    params = StdioServerParameters(
        command=sys.executable,
        args=["harness/mcp_server.py"],
        cwd=RACINE,
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            print("OUTILS DECOUVERTS :")
            resultat = await session.list_tools()
            for o in resultat.tools:
                print(f"  - {o.name}")

            print("\nAPPEL DE calculer_residu :")
            r = await session.call_tool("calculer_residu", {
                "bvps": 7.867, "roe": 0.1306,
                "rf": 0.03, "beta": 1.1, "erp": 0.05, "g": 0.02})
            print(r.content[0].text)

            print("\nAPPEL AVEC REFUS (g=0.085) :")
            r2 = await session.call_tool("calculer_residu", {
                "bvps": 7.867, "roe": 0.1306,
                "rf": 0.025, "beta": 1.0, "erp": 0.065, "g": 0.085})
            print(r2.content[0].text)

            print("\nAPPEL interroger_graphe (faits SAN.MC) :")
            r3 = await session.call_tool("interroger_graphe",
                {"type_question": "faits", "ticker": "SAN.MC",
                 "metrique": "fonds_propres"})
            print(r3.content[0].text[:300])

            print("\nAPPEL interroger_graphe (absents SAN.PA) :")
            r4 = await session.call_tool("interroger_graphe",
                {"type_question": "absents", "ticker": "SAN.PA"})
            print(r4.content[0].text)


asyncio.run(main())