# Architecture

```text
Browser or CLI → CSV parsing and schema → validated plan → five tools
                                              ↓              ↓
                                        current fingerprint  evidence → exports
```

CSV parsing retains raw UTF-8 field strings and constructs a separately typed view.
An explicit schema controls null markers, decimal separators, and dates. A successful
schema revision changes the dataset fingerprint and invalidates dependent analyses.
The fingerprint hashes raw bytes and canonical schema configuration.

The bounded executor validates references, operation types and parameter shapes before
dispatch. Its five operations describe, filter, aggregate, check quality and produce
charts. Exact decimal arithmetic and overflow-safe integers are the authority for
table values. Matplotlib renders display-only PNGs from verified evidence. A provider
can propose a plan or explanation. Facts come from executed tools.

Datasets, views and analyses belong to a local session and expire after inactivity.
A deletion removes the dataset and its associated results. Exports use generated
identifiers and the browser renders user content as text. No arbitrary code, SQL,
network operation or file read is exposed to the planner.

## Trust and operations

FastAPI serves same-origin HTML, CSS and JavaScript. The CLI uses the same domain
service as the API. The local server bounds requests, rejects cross-origin browser
access, assigns request IDs and returns safe error envelopes. Secrets stay in the
server environment. Default logs omit user source and model payloads.

The package includes the browser resources and bundled demo inputs. A lock file
pins the resolved dependency set. CI verifies offline behavior, package builds
and browser flows using synthetic fixtures. Deployment is local by default.
