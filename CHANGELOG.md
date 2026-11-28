# Changelog

## 0.1.1

- Detect delimiters in wide CSVs when the sample ends inside a quoted record.
- Display full-width integers exactly in browser previews and analysis results.
- Count conversion errors for filtered rows independently of the displayed sample limit.
- Resolve exact-case column names and preserve apostrophes in literal filters. Avoid metric-name collisions in generated plans.
- Reject unsupported quantities in live explanations and validate provider URLs before sending a request.

## 0.1.0

- Initial offline browser, API and CLI workflows.
- Versioned data contracts, synthetic fixtures and evaluation runner.
- Optional bounded OpenAI-compatible provider and local Docker setup.
