# Security policy

## Supported versions

| Version | Supported |
| --- | --- |
| 3.x | Yes |
| 2.x | Security fixes until 2027-07-01 |
| 1.0.x | Security fixes until 2027-05-15 |
| < 1.0 | No |

## Reporting a vulnerability

Please do not open a public issue for security vulnerabilities.

Report suspected vulnerabilities privately using one of the following:

- GitHub's private vulnerability reporting: open the repository's **Security**
  tab and choose **Report a vulnerability**.
- Email the maintainer at **syedwaleedahmed9@gmail.com** with a description of
  the issue, steps to reproduce, and any relevant logs (with secrets redacted).

You can expect an acknowledgement within a few business days. Once the issue is
confirmed, a fix will be prepared and released, and the report will be credited
unless you prefer to remain anonymous.

## Threat model (public web deployment)

The web app accepts anonymous input and spends a shared, limited budget of
free API quota. The main risks and their controls:

| Threat | Controls |
| --- | --- |
| **Quota exhaustion / abuse** — one visitor burns the free LLM or search quota | Per-IP hourly and daily job limits and a global daily limit (counted in the database); bounded queue (`MAX_QUEUED_JOBS`) and concurrency (`MAX_CONCURRENT_JOBS`); per-IP API request rate limit; per-IP cap on concurrent event streams; fixed limits for each run (at most 8 searches, 16 pages and a set number of statements that are checked); result cache and request de-duplication so repeats cost nothing; wall-clock timeout per job. The API is **not** a general LLM proxy: it only runs the fixed research workflow. |
| **Prompt injection** via the topic or web pages | The order of the steps is fixed in code, and **no agent has a tool**: a model only returns JSON of a fixed structure or the text of the report, so an instruction on a page cannot start a search, open an address or run code. Hidden text is removed from a page, and what looks like one of the prompt's delimiters or a chat role is removed from pages and from user input. Both are framed as data. The Researcher, who sees page text, can only return sentence numbers and short statements; the Writer never sees a page; the Fact-checker compares each statement with the page again. A page can still contain false claims, and a successful injection can at worst degrade a report. |
| **SSRF** | The server opens web pages, but only addresses that the search provider returned, never one from a user or a model. The reader allows `http(s)` on the default ports and public addresses only: every resolved address and every redirect is checked, and the connection goes to the checked address. It reads text only, at most 1 MB and 30 seconds per page, four pages at a time, and it sends no cookies or credentials. When a result is one of Google's own redirect links, the server asks `www.google.com` for the address behind it. All other requests go to the configured model and search providers; their base URLs come only from the operator's configuration. |
| **XSS / malicious links** in AI output | Links, images and HTML that a model writes, or that stand in a page title, become plain text before the report is saved, so only the links that code built from the sources work, in exports too. The frontend renders Markdown without raw HTML; links are restricted to `http(s)`, open with `rel="noopener noreferrer nofollow"`; strict Content-Security-Policy (`script-src 'self'`, `connect-src 'self'`, `frame-ancestors 'none'`); `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, HSTS over HTTPS. |
| **Fabricated or unsupported citations** | Code copies every quote from the page and builds every link, so a report cannot link to an address that the search did not return or quote words that are not on the page. Each statement is compared with the sentences it cites; what does not hold is corrected or removed, and what could not be checked is marked. The check is done by a language model and can be wrong, which the report says. |
| **Unauthorised job control** | Job ids are 128-bit random values (capability URLs). Cancelling requires an owner token returned once at creation; only its SHA-256 hash is stored and it is compared in constant time. |
| **Information leakage** | Errors use a stable envelope with user-safe messages; stack traces and provider payloads are only logged server-side. Credentials are never sent to the browser, logged, or included in `repr()` output. |
| **Privacy** | Client IPs are never stored or logged — only salted SHA-256 hashes (`IP_HASH_SALT`). The app sends no telemetry. The topic and the instructions go to the configured model provider, and the search queries to the search provider; the pages that are read see the address of the server, not of the visitor. Finished jobs are deleted after `JOB_RETENTION_DAYS`. |
| **Oversized requests** | `MAX_REQUEST_BYTES` body limit (checked on `Content-Length` and while streaming), field length limits, and a maximum report size. |
| **CORS** | Same-origin by default; cross-origin access only for explicitly listed `CORS_ORIGINS` (wildcards are rejected). |
| **Client IP spoofing** | The client IP comes from headers a trusted edge overwrites (`CLIENT_IP_HEADERS`, e.g. Cloudflare's `CF-Connecting-IP` on Render), validated as IP addresses; otherwise from `X-Forwarded-For` only when `TRUSTED_PROXY_HOPS` is set, using the entry appended by the outermost trusted proxy — never the client-controlled left-most entry. |
| **Container hardening** | The image runs as a non-root user, contains no secrets (`.dockerignore` excludes `.env`), and needs no runtime downloads. |

## Handling secrets

The application requires API credentials (`GROQ_API_KEY`, `SERPER_API_KEY`, and
optionally others such as `TAVILY_API_KEY` or `DATABASE_URL`). To keep them safe:

- Store credentials only in a local `.env` file or your host's secret store
  (e.g. Render environment variables). `.env` is git-ignored and must never be
  committed; commit only `.env.example`, which contains placeholders.
- Never paste real keys into issues, pull requests, logs, or screenshots.
- Rotate any key that may have been exposed. Groq keys can be rotated at
  <https://console.groq.com/keys> and Serper keys at <https://serper.dev/api-keys>.
- Keys are passed explicitly to each provider client and are not copied into
  the process environment.

## Dependency advisories

CI runs `pip-audit` and `npm audit` on every push and once a week, and Dependabot proposes
updates. Every advisory fails the audit; there are no exceptions (2027-01-01).
