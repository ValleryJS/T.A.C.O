# Development status

0.1.2 development branch; CI and live validation pending. Previous 0.1.1 release run 46609614816 stopped at missing signing credentials; latest release availability not verified. Do not bypass this guard. Previous release logs confirmed 16 frontend tests passed and reported six npm audit findings (including two critical); investigate dependency advisories before production. Native schema is experimental, not validated against live gameplay. Proto3 default scalar omission may mean explicit zero/false is unavailable; avoid fabricated warnings. Named vessel changes are only a heuristic, not a unique ship identifier.

Next: check Windows CI, inspect actual game telemetry schema and add diagnostic capture with user consent; verify signed upgrade from installed release; audit dependencies; then extend voice events. ElevenLabs recordings and physical gameplay testing remain outstanding.
