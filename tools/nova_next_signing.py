"""Fail closed before producing a signed APK for the separate Nova Android line."""
import argparse
import base64
import binascii
import hmac
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field

PACKAGE = "com.perchikhot.novagame.next"
LEGACY_PIN = "0c9e5d8a2e5f8195a458edae8b817d8643f2c49aeedff43c94a6afa452c104a6a"
VERSION_FILE = Path(__file__).resolve().parents[1] / "nova-next-version.properties"
ENV_KEYS = (
    "NOVA_NEXT_CERT_SHA256", "NOVA_NEXT_LAST_PUBLISHED_VERSION_CODE",
    "NOVA_NEXT_KEYSTORE_BASE64", "NOVA_NEXT_KEYSTORE_PASSWORD",
    "NOVA_NEXT_KEY_ALIAS", "NOVA_NEXT_KEY_PASSWORD",
)


class SigningError(ValueError):
    pass


@dataclass(frozen=True)
class Config:
    fingerprint: str
    keystore: bytes = field(repr=False)


def validate(env, version_code):
    for name in ENV_KEYS:
        if not env.get(name) or not env[name].strip():
            raise SigningError(f"Missing required input: {name}")
    fingerprint = env["NOVA_NEXT_CERT_SHA256"].strip().lower()
    if not re.fullmatch(r"[0-9a-f]{64}", fingerprint) or fingerprint == LEGACY_PIN:
        raise SigningError("Use the distinct, 64-hex SHA-256 fingerprint of the new certificate.")
    previous = env["NOVA_NEXT_LAST_PUBLISHED_VERSION_CODE"]
    if not re.fullmatch(r"0|[1-9][0-9]{0,9}", previous):
        raise SigningError("Last distributed versionCode must be an explicit non-negative integer.")
    if not 0 <= int(previous) < version_code <= 2_100_000_000:
        raise SigningError("The new versionCode must be greater than the last distributed code.")
    encoded = env["NOVA_NEXT_KEYSTORE_BASE64"]
    if len(encoded) > 48 * 1024:
        raise SigningError("Keystore input exceeds the GitHub Actions secret limit.")
    try:
        key = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error):
        raise SigningError("Keystore input is not valid, single-line base64.") from None
    if not key:
        raise SigningError("Decoded keystore input is empty.")
    return Config(fingerprint, key)


def check_apk(signature, metadata, fingerprint, version_code, version_name):
    signers = re.findall(r"^Signer #(\d+) certificate SHA-256 digest: ([a-fA-F0-9]{64})\s*$",
                         signature, re.MULTILINE)
    if len(signers) != 1 or signers[0][0] != "1" or not hmac.compare_digest(
        signers[0][1].lower(), fingerprint
    ):
        raise SigningError("The APK does not have exactly one signer matching the pinned certificate.")
    expected = (PACKAGE, str(version_code), version_name)
    found = re.findall(r"^package: name='([^']+)' versionCode='([^']+)' versionName='([^']+)'.*$",
                       metadata, re.MULTILINE)
    if found != [expected]:
        raise SigningError("APK package/version does not match the approved Nova Next configuration.")


def tool(args, failure):
    try:
        return subprocess.run(args, check=True, text=True, capture_output=True).stdout
    except (OSError, subprocess.CalledProcessError):
        # Tool diagnostics can contain key names/file paths. Do not print them.
        raise SigningError(failure) from None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("sdk_tools", type=Path)
    parser.add_argument("unsigned_apk", type=Path)
    parser.add_argument("output_apk", type=Path)
    args = parser.parse_args()
    values = dict(line.split("=", 1) for line in VERSION_FILE.read_text().splitlines() if line)
    version_code = int(values["versionCode"])
    version_name = values["versionName"]
    config = validate(os.environ, version_code)
    if args.output_apk.exists() or not args.unsigned_apk.is_file():
        raise SigningError("Expected an unsigned input APK and a new output path.")
    sign_tool = args.sdk_tools / "apksigner"
    aapt = args.sdk_tools / "aapt2"
    # The staged key and rejected APK live in a mode-0700 runner directory;
    # the only file copied to the artifact path has passed every check.
    with tempfile.TemporaryDirectory(prefix="nova-next-sign-", dir=os.environ.get("RUNNER_TEMP")) as temp:
        temp = Path(temp)
        key = temp / "nova-next.jks"
        signed = temp / "candidate.apk"
        with open(key, "xb", opener=lambda path, flags: os.open(path, flags, 0o600)) as stream:
            stream.write(config.keystore)
        tool([
            str(sign_tool), "sign", "--ks", str(key), "--ks-type", "JKS",
            "--ks-key-alias", os.environ["NOVA_NEXT_KEY_ALIAS"],
            "--ks-pass", "env:NOVA_NEXT_KEYSTORE_PASSWORD",
            "--key-pass", "env:NOVA_NEXT_KEY_PASSWORD",
            "--out", str(signed), str(args.unsigned_apk)
        ], "Android signing failed; verify the keystore, alias and passwords.")
        signature = tool([str(sign_tool), "verify", "--verbose", "--print-certs", str(signed)],
                         "Android APK signature verification failed.")
        metadata = tool([str(aapt), "dump", "badging", str(signed)], "Android APK metadata check failed.")
        check_apk(signature, metadata, config.fingerprint, version_code, version_name)
        with args.output_apk.open("xb") as destination, signed.open("rb") as source:
            shutil.copyfileobj(source, destination)
    print(f"Verified {PACKAGE} {version_name} (versionCode {version_code}), SHA-256 cert {config.fingerprint}")


if __name__ == "__main__":
    try:
        main()
    except (SigningError, OSError, KeyError, ValueError) as error:
        raise SystemExit(f"Nova Next signing refused: {error}") from None
