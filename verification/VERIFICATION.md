# Kit verification (not runtime certification)

Actual checks run in preparation of this kit:

- `python verification/check_fixtures.py`: PASS on all 4 definition/fixture pairs against initial JSON Schemas plus selected semantic checks.
- `python verification/check_ui.py`: PASS on 4 simulated strategies, SHA-256 of generated Markdown compared with Python hashlib, missing output failure, heartbeat expiry/retry, human wait/reject, identity edit reflected in diagram, no browser page errors. Chromium loaded HTML into a blank page because direct local and localhost navigation were blocked by environment policy. The test exercised the SHA-256 fallback. File import/export and browser localStorage persistence are not end-to-end tested in this environment.

These tests validate only the supplied fixture/profile and reference UI. None of the real runtime acceptance requirements should be marked passed on this basis. Full schemas, arbitrary expression evaluation, durable storage, actual agent/script execution, real heartbeat/termination, authentication, fencing and formal checker remain for implementation. The reference UI has fixed simulated strategies and cannot execute arbitrary authored definitions.
