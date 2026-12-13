# Changelog

## 2026-12-13

- Prepared the supplied CoNLL-2014 archive using both canonical `noalt` M2
  references and recorded corpus counts and category totals.
- Preserved alternative annotator corrections per source sentence and made
  evaluation accept any retained reference.
- Saved separate CoNLL metrics and comparison outputs without overwriting the
  curated-set results.
- Restricted default CORS to local frontend origins and documented the
  production frontend origin as a required Render setting.
- Made the production API URL an explicit frontend configuration value,
  added a browser request timeout, and improved invalid-response messaging.
- Documented the separate Render services, manual dashboard steps,
  production verification checklist, and actual CoNLL evaluation results.
- Added regression tests for archive parsing, reference handling,
  evaluation, CORS, and LanguageTool fallback behavior.
