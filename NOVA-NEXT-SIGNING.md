# Nova Android Next: separate signing line

This is deliberately **not** an update for an existing Nova Game installation. It uses
`com.perchikhot.novagame.next` (launcher name **NOVA GAME NEXT**), starts with its
own local data, and installs beside the existing app. Do not use a new key for the
old app. The legacy workflow, package, versioning and pinned certificate are unchanged.

## Before the first authorized signing run

1. In GitHub's repository settings, create the environment `nova-android-new-signing`.
   Restrict deployments to the exact branch `prep/nova-android-new-signing-20261204`,
   configure a required reviewer, and disallow self-approval and bypass where available.
   Review the selected commit before approving any job that receives the key.
2. Keep a backed-up, dedicated JKS and its passwords offline. Use
   `keytool -exportcert -alias ALIAS -keystore /path/to/key.jks | sha256sum`
   locally to obtain the new **public certificate fingerprint**. Do not put the
   keystore, base64 or passwords in a commit, chat, upload artifact or shell history.
3. In the environment's **secrets**, enter `NOVA_NEXT_KEYSTORE_BASE64` (single-line
   base64), `NOVA_NEXT_KEYSTORE_PASSWORD`, `NOVA_NEXT_KEY_ALIAS` and
   `NOVA_NEXT_KEY_PASSWORD` via GitHub's secret-entry UI. These names intentionally
   differ from the production variables. In the same environment's **variables** add
   `NOVA_NEXT_CERT_SHA256` (64 hex digits, no separators) and
   `NOVA_NEXT_LAST_PUBLISHED_VERSION_CODE` (`0` only before the first distribution).
4. After secrets and environment protections are in place, set the repository
   Actions variable `NOVA_NEXT_SIGNING_ENABLED=true` and push a reviewed commit on
   that branch. The signing job must pass the synthetic CI first, and only the
   environment's approved signing step sees the key. Leave it disabled outside
   a planned candidate run. No job creates a GitHub Release.
5. Download `NovaGame-Android-Next-signed-candidate` from that successful Actions
   run. The ZIP contains the signed APK, APK SHA-256, and source commit.
   The repository is public: do not treat a GitHub Actions artifact as private storage.

## Subsequent builds

Use the **same** new-line keystore and fingerprint for all upgrades. Update the
last-distributed-version variable after distribution. Increase `versionCode` in
`nova-next-version.properties` before generating the next candidate; bump its
`versionName` as appropriate. This monotonic check relies on the operator keeping
the last-distributed marker current. Missing keys/variables, wrong signers,
wrong package IDs, and equal or older version codes reject the candidate before
anything is uploaded. The synthetic job uses a disposable key only; it never uploads it
or the synthetic APK.
