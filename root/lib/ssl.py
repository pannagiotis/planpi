"""Encrypted connections: the client side of TLS 1.2 and 1.3.

Whom to trust is in the file /lib/certificates.pem. More can be added to it, or given to
create_default_context(cafile=...)."""
import _tls
from _tls import SSLError, SSLCertVerificationError

CERTIFICATES = "/lib/certificates.pem"
CERT_NONE, CERT_OPTIONAL, CERT_REQUIRED = 0, 1, 2
PROTOCOL_TLS_CLIENT = PROTOCOL_TLS = 16
CertificateError = SSLCertVerificationError
OPENSSL_VERSION = "Mbed TLS 4.1.2"
_known = {}


def _load(path):
    if path not in _known:
        with open(path, "rb") as f:
            _known[path] = _tls.Certificates(f.read())
    return _known[path]


class SSLContext:
    def __init__(self, protocol=PROTOCOL_TLS_CLIENT):
        self.verify_mode = CERT_REQUIRED
        self.check_hostname = True
        self._certificates = None
        self._protocol = None

    def load_verify_locations(self, cafile=None, capath=None, cadata=None):
        self._certificates = _tls.Certificates(cadata) if cadata else _load(cafile)

    def load_default_certs(self, purpose=None):
        self._certificates = _load(CERTIFICATES)

    def set_alpn_protocols(self, protocols):
        """What will be spoken, such as ["http/1.1"]. Only the first is offered."""
        self._protocol = protocols[0] if protocols else None

    def wrap_socket(self, sock, server_side=False, do_handshake_on_connect=True, suppress_ragged_eofs=True, server_hostname=None):
        if server_side:
            raise NotImplementedError("only the client side")
        if self.verify_mode == CERT_NONE:
            return _tls.wrap(sock, server_hostname, None, self._protocol)
        if not self.check_hostname:
            raise NotImplementedError("certificates without the name of the host")
        return _tls.wrap(sock, server_hostname, self._certificates or _load(CERTIFICATES), self._protocol)


def create_default_context(purpose=None, cafile=None, capath=None, cadata=None):
    context = SSLContext()
    if cafile or cadata:
        context.load_verify_locations(cafile, capath, cadata)
    return context


def _create_unverified_context():
    context = SSLContext()
    context.check_hostname = False
    context.verify_mode = CERT_NONE
    return context
