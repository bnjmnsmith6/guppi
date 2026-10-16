# Withheld case author kit: DI-0 (offline Device Intelligence)

You are the **independent author** of a withheld test set for GUPPI DI-0. You have not seen the implementation or its tests and must
not look for them: read **only** the three files in your kit directory (`SPEC.md`, `PROPOSAL.md`, `TEST-PLAN.md`). Do not read anything
else on this machine, do not run code, and make no network request. You write expectations from the specification, as a specifier would.

## Your job
Write **20 cases** (ids `X01` to `X20`) to `cases.json` in the output directory you are given, in the format of SPEC.md section 11.
* Aim at what is easy to get wrong: boundaries (exact expiry second, the 300-second skew, exactly 256 characters, exactly 5 redirect
  hops is out of scope here since there is no `research` case type), check-order interactions, provenance subtleties (derived records,
  router leases, owner records, config-entry scoping, serial without model), address spellings, and approval replay, tampering and
  revocation sequences arriving through the registrar.
* Cover at least: 5 `approval` cases (including at least one revoked-after-use and one key-registry change), 4 `identity`, 3 `proxy` or
  `url`, 1 `tls`, 2 `extraction`, 2 `capability`, 1 `firmware`, 1 `outbound`. The rest are your choice.
* Do not copy the test plan's example cases word for word; vary them or combine them.
* Each check has exactly one expected result, derived from SPEC.md. Write the derivation (cite the section). If SPEC.md does not
  determine a result, do not include the case; put the question under `"ambiguities"` and write another case instead.
* Use only placeholder data: no real credentials, real household identifiers, or real device serials. "Public" addresses only from
  SPEC.md 6.4.

## Hand-back
Write `cases.json`, then return only: the file name, its byte length and its SHA-256 (hex), and the number of ambiguities. Do not
describe the cases.
