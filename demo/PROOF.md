# GAMA-OS / GAMA-L — demo dokaz (23.11.2026)

**Zadatak:** jedna svakodnevna stvar — SQL tabela → filter → `prove` (dokaz) → `verify`.

| Stavka | Vrijednost |
|---|---|
| Host | vmi3557242 (Contabo), Python 3.12.3 |
| `check` | OK, rc=0, 328 ms |
| `run` | proof + `{"ok": true}`, rc=0, 255 ms |
| drugi `run` | isti `sha256` (c6b3c72a…) — deterministički, rc=0, 309 ms |
| Slika | `demo.png` — sha256 `81cc6e708431004ee28dd14292e3e11d4ef4d9509bba9a70fb544aa049c41848` |
| Transkript | `demo_transcript.txt` — sha256 `d156406448fd70a6f53c2c2ac3f6dd64b18dea5d31df195cb888a5784cbf0156` |

**Reprodukcija:** `./demo.sh` (skripta je u ovom folderu; ne traži mrežu ni ključeve).

**Šta demo pokazuje:** jezik izvršava stvarni kod, pravi zapis sa hash-om i sam provjerava zapis.
**Šta demo NE pokazuje:** podaci su ugrađeni mock (`customers`), iznos 117,00 — to nije naš ERP.
Za ERP dokaz treba audita iz registra (20–30 akcija nad VP2026).
