# Third-party notices

## GitLeak Radar detection-rule adaptation

`src/dlpilot/privacy/secrets.py` adapts credential-detection rule families and selected in-memory anti-evasion behavior from [gecekusu1979/gitleak-radar](https://github.com/gecekusu1979/gitleak-radar), version **1.5.5** ([tagged rule source](https://github.com/gecekusu1979/gitleak-radar/blob/v1.5.5/src/detectors/rules.ts)). The upstream project and rule catalogue are licensed under **GNU GPL version 3 or later**. The DLPilot translation is marked `GPL-3.0-or-later` in its source file. Upstream license text: [GNU GPL-3.0](https://www.gnu.org/licenses/gpl-3.0.txt).

The rule adaptation was written for DLPilot's in-memory content scanning. It includes bounded Unicode/hex/octal escape normalization, Base64/Base64URL/Base58/Base85/hex payload checks, entropy filtering, and three-line sliding windows; findings keep coordinates only and point to the encoded span when appropriate. It is not the GitLeak Radar scanner and does not include its CLI, filesystem/archive traversal, Git-history scanning, API verification, Aho-Corasick engine, reporting, or other implementation code. Provider-side live verification is intentionally omitted so email scanning never sends secrets to external services.
