# Security notes

- Credentials are read from the environment (`GAMAL_SQL_*`, `GAMAL_SMTP_*`). A
  password must never be committed; if one ever was, rotate it.
- The earlier history of this repository contained a hardcoded database and SMTP
  password. Those credentials are compromised and must be treated as public until
  rotated. The repository is private while that history is cleaned.
- Report issues to renato@gamatrade.ba with `[gama-lang-security]`.
