"""Serve the production build and API on a local IPv4 address over HTTPS."""

import argparse
from datetime import datetime, timedelta, timezone
import ipaddress
import os
from pathlib import Path
import secrets

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
from fastapi.staticfiles import StaticFiles
import uvicorn


def certificate_name(name):
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])


def make_certificate(subject, issuer, key, expires):
    now = datetime.now(timezone.utc)
    return (
        x509.CertificateBuilder().subject_name(subject).issuer_name(issuer)
        .public_key(key.public_key()).serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + expires)
    )


def setup_tls(address, directory):
    directory.mkdir(parents=True, exist_ok=True)
    root_file = directory / "smartcampus-lan-ca.crt"
    cert_file = directory / "server.pem"
    key_file = directory / "server-key.pem"
    if all(path.is_file() for path in (root_file, cert_file, key_file)):
        certificate = x509.load_pem_x509_certificate(cert_file.read_bytes())
        if (any(isinstance(extension.value, x509.AuthorityKeyIdentifier) for extension in certificate.extensions)
                and certificate.not_valid_after_utc > datetime.now(timezone.utc) + timedelta(days=1)):
            return root_file, cert_file, key_file

    root_key = ec.generate_private_key(ec.SECP256R1())
    root_name = certificate_name("SmartCampus Local Wi-Fi")
    root = (
        make_certificate(root_name, root_name, root_key, timedelta(days=365))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(root_key.public_key()), critical=False)
        .add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), critical=True)
        .sign(root_key, hashes.SHA256())
    )
    server_key = ec.generate_private_key(ec.SECP256R1())
    certificate = (
        make_certificate(certificate_name(str(address)), root_name, server_key, timedelta(days=365))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(root_key.public_key()), critical=False)
        .add_extension(x509.KeyUsage(True, False, False, False, False, False, False, False, False), critical=True)
        .add_extension(x509.SubjectAlternativeName([x509.IPAddress(address)]), critical=False)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .sign(root_key, hashes.SHA256())
    )
    root_file.write_bytes(root.public_bytes(serialization.Encoding.PEM))
    cert_file.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    key_file.write_bytes(server_key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    ))
    return root_file, cert_file, key_file


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", required=True, type=ipaddress.IPv4Address)
    parser.add_argument("--port", type=int, default=8443)
    options = parser.parse_args()
    if not any(options.host in ipaddress.IPv4Network(network) for network in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")):
        parser.error("Choose a private Wi-Fi IPv4 address.")
    project = Path(__file__).resolve().parents[2]
    frontend = project / "frontend" / "dist"
    if not (frontend / "index.html").is_file():
        parser.error("Build the frontend with npm run build first.")
    os.environ["SECRET_KEY"] = secrets.token_urlsafe(48)
    from app.main import app

    app.router.routes[:] = [route for route in app.router.routes if getattr(route, "path", None) != "/"]
    app.mount("/", StaticFiles(directory=frontend, html=True))
    root, certificate, key = setup_tls(
        options.host, Path.home() / ".smartcampus-lan" / str(options.host),
    )
    print(f"Wi-Fi URL: https://{options.host}:{options.port}/", flush=True)
    print(f"Trust this public certificate on your devices: {root}", flush=True)
    uvicorn.run(app, host=str(options.host), port=options.port,
                ssl_certfile=str(certificate), ssl_keyfile=str(key))


if __name__ == "__main__":
    main()
