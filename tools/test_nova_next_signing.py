import unittest
from nova_next_signing import validate, check_apk, SigningError

PIN = "ab" * 32
ENV = {
    "NOVA_NEXT_CERT_SHA256": PIN,
    "NOVA_NEXT_LAST_PUBLISHED_VERSION_CODE": "0",
    "NOVA_NEXT_KEYSTORE_BASE64": "dGVzdC1zdWJzdGl0dXRl",
    "NOVA_NEXT_KEYSTORE_PASSWORD": "synthetic",
    "NOVA_NEXT_KEY_ALIAS": "synthetic",
    "NOVA_NEXT_KEY_PASSWORD": "synthetic",
}
METADATA = "package: name='com.perchikhot.novagame.next' versionCode='1' versionName='1.0.0'"

class SigningTests(unittest.TestCase):
    def test_complete_configuration_and_anchors(self):
        self.assertEqual(validate(ENV, 1).fingerprint, PIN)
        self.assertEqual(validate(ENV, 1).keystore, b"test-substitute")

    def test_each_missing_value_fails(self):
        for key in ENV:
            with self.subTest(key=key), self.assertRaises(SigningError):
                validate({k: v for k, v in ENV.items() if k != key}, 1)

    def test_version_cannot_be_reused_or_downgraded(self):
        for value in ["1", "500", "-1", "1.0", ""]:
            with self.subTest(value=value), self.assertRaises(SigningError):
                validate(ENV | {"NOVA_NEXT_LAST_PUBLISHED_VERSION_CODE": value}, 1)

    def test_fingerprint_must_be_explicit_full_hex_and_different_from_legacy(self):
        for pin in ["gh" * 32, "ab", "0c9e5d8a2e5f8195a458edae8b817d8643f2c49aeedff43c94a6afa452c104a6a"]:
            with self.subTest(pin=pin), self.assertRaises(SigningError):
                validate(ENV | {"NOVA_NEXT_CERT_SHA256": pin}, 1)

    def test_keystore_requires_valid_base64(self):
        with self.assertRaises(SigningError):
            validate(ENV | {"NOVA_NEXT_KEYSTORE_BASE64": "not+base64!!!"}, 1)

    def test_exactly_one_signer_and_matching_package_and_version(self):
        signer = f"Signer #1 certificate SHA-256 digest: {PIN}\n"
        check_apk(signer, METADATA, PIN, 1, "1.0.0")
        cases = [
            (signer, METADATA.replace(".next'", "'")),
            (signer, METADATA.replace("versionCode='1'", "versionCode='2'")),
            (signer, METADATA.replace("versionName='1.0.0'", "versionName='2.0.0'")),
            (signer.replace(PIN, "cd" * 32), METADATA),
            (signer + f"Signer #2 certificate SHA-256 digest: {PIN}\n", METADATA),
            ("", METADATA),
        ]
        for certificate, metadata in cases:
            with self.subTest(certificate=certificate, metadata=metadata), self.assertRaises(SigningError):
                check_apk(certificate, metadata, PIN, 1, "1.0.0")

if __name__ == "__main__":
    unittest.main()
