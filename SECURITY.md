# Security policy

## Supported versions

| Version | Security fixes |
| --- | --- |
| 3.x | Yes |
| 2.x | Until 2027-07-01 |
| 1.0.x | Until 2027-05-15 |
| Older | No |

## Report a vulnerability

Please do not open a public issue. Use one of these ways:

- On GitHub, open the **Security** tab of the repository and choose **Report a vulnerability**.
- Write to **syedwaleedahmed9@gmail.com**.

Describe what an attacker can do, the steps to reproduce it and the version. Remove keys and personal data from logs.

You can expect an answer within a few business days. When the problem is confirmed, a fix is prepared and released, and
you are named in the release notes if you want. Please wait with a publication until the fix is out.

Do not test against the public demo with many requests: its quotas are shared by all visitors. A local server behaves
the same.

## How the application protects itself

The server accepts requests from people without an account, opens web pages that others wrote, and spends quota that all
visitors share. This section describes the protection for each of these risks, and its limits.

### Hostile web pages

A page can contain instructions for language models.

- **No agent has a tool.** A model returns JSON with a fixed structure or the text of the report. Code decides the next
  step, so an instruction on a page cannot open an address, run code or read a secret.
- **Hidden text is removed**, such as elements with `hidden`, `aria-hidden` or `display: none`. Text that looks like a
  delimiter of a prompt or a chat role is removed too, from pages and from the input of visitors.
- **Few agents see page text.** The Researcher returns only numbers of sentences and short statements. The Writer works
  from these findings. The Fact-checker sees the quoted sentences with their neighbours, and a correction up to 1,500
  characters of the closest sentences.
- **Generated code is never run.** Python examples are parsed to check their syntax.

What remains:

- A page can contain false statements, and a manipulated model can select badly or word something wrongly.
- The Researcher can name what is still missing, and these words become the query of a further search. A run has at most
  one of these with the depth `standard` and two with `deep`. A page can thus influence what is searched, but not how
  often, and the results pass the same checks.
- Text that is hidden by an external stylesheet or by colour and opacity is not recognised.

### Requests to other servers

The server opens pages, which must not be used to reach internal systems.

- It opens only addresses that a search returned, never one from a visitor or a model.
- Only `http` and `https` on their default ports are allowed. All addresses of a host name are resolved and have to be
  public; the connection goes to the checked address. Each of up to four redirects passes the same checks.
- It reads text only, at most 1 MB and 30 seconds per page, and sends no cookies or credentials.
- If a result is a redirect address of Google, the server asks `www.google.com` for the target.
- All other requests go to the model and search providers that the operator configured.

### Output of the models

- Links, images and HTML that a model writes become plain text before the report is stored. Links in a report come from
  code and lead to pages that were read.
- The website renders Markdown without HTML and allows only `http` and `https` links. A Content-Security-Policy allows
  scripts from the own address only. `X-Frame-Options`, `X-Content-Type-Options` and, over HTTPS, HSTS are set.
- The interactive API page at `/api/docs` loads its scripts from a public CDN and has a wider policy for that. Set
  `ENABLE_API_DOCS=false` to switch it off.
- The check of statements is done by a language model and can be wrong. Every report says so.

### Access to runs and workspaces

- The id of a run has 128 random bits. Whoever has the link can read the run. Cancelling, continuing and deleting need
  the owner token or the key of its workspace.
- A workspace is opened by a key of 256 random bits, which the browser makes. It is sent in a header and never in an
  address. The server stores only SHA-256 hashes of keys and tokens.
- The key is all there is. Who copies it has full access, and a lost one cannot be replaced. The website keeps it in the
  local storage of the browser and can save it as a recovery file; treat this file like a password.

### Abuse of the shared quota

- Runs are limited for each address by the hour and the day, and for all visitors by the day. Plans shown before a run
  have limits of their own. Deleting a run does not give quota back.
- The queue, the number of runs at the same time, the duration of a run, its searches, pages and checked statements are
  bounded.
- Requests to the API, open event streams and the size of a request are limited.
- The API runs only this research workflow. It cannot be used as a general access to a language model.
- The address of a client is taken only from a header that the operator has declared as trustworthy, see
  [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md#the-address-of-visitors).
- Other websites can call the API only if the operator lists them in `CORS_ORIGINS`; `*` is refused.

### Privacy

- Addresses of visitors are stored only as salted hashes, and they are not written to the log. Set `IP_HASH_SALT` to a
  secret of your own.
- The topic, the instructions and the text of pages go to the model provider, the search queries to the search provider.
  The pages see the address of the server, not of the visitor. The application sends no telemetry.
- Runs expire, and visitors can delete a run or a whole workspace at any time. A deleted run leaves a row without topic
  and content for up to a day, which counts for the quota.

### Errors

Error messages have a fixed form and contain no internal details. The log of the server has them under the request id.
Keys are not part of log messages, and the browser never receives them.

## Operate it safely

- Keep keys in `.env` or in the secret store of your host. Git ignores `.env`, and the Docker image does not contain it.
- Replace a key that may have been seen by others: [Groq](https://console.groq.com/keys),
  [Serper](https://serper.dev/api-keys).
- Put HTTPS in front of the server. The container runs as a user without rights.
- Watch the releases of this repository for fixes.

## Dependencies

CI audits Python and npm packages on every change and once a week. Every known vulnerability in a package of the Python
application fails the audit, and so does one of the level high or critical in a package of the website. There are no
exceptions. Dependabot proposes updates.
