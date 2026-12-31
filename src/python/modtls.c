/* The _tls module: encrypted connections (TLS 1.2 and 1.3), by Mbed TLS. root/lib/ssl.py
 * makes CPython's ssl module of it. */
#include <string.h>

#include "py/mperrno.h"
#include "py/mphal.h"
#include "py/objstr.h"
#include "py/runtime.h"
#include "py/stream.h"
#include "shared/timeutils/timeutils.h"
#ifndef NO_QSTR                                 /* set while the build only collects names */
#include "mbedtls/ssl.h"
#include "mbedtls/ssl_ticket.h"
#include "mbedtls/pk.h"
#include "mbedtls/x509_crt.h"
#include "mbedtls/platform_time.h"
#include "mbedtls/platform_util.h"
#include "psa/crypto.h"
#endif
#include "port.h"

/* ---- what Mbed TLS asks for ---- */
void *tls_calloc(size_t n, size_t size) { return size && n > PROGRAM_HEAP / size ? NULL : m_tracked_calloc(n, size); }
void tls_free(void *p) { if (p) m_tracked_free(p); }
long long tls_time(long long *t) { long long now = mp_hal_time_ns() / 1000000000; if (t) *t = now; return now; }
mbedtls_ms_time_t mbedtls_ms_time(void) { return uptime_us() / 1000; }
void mbedtls_platform_zeroize(void *p, size_t n) { memset(p, 0, n); asm volatile("" :: "r"(p) : "memory"); }

struct tm *mbedtls_platform_gmtime_r(const mbedtls_time_t *t, struct tm *out) {
    timeutils_struct_time_t v;
    timeutils_seconds_since_epoch_to_struct_time(*t, &v);
    *out = (struct tm){ .tm_year = v.tm_year - 1900, .tm_mon = v.tm_mon - 1, .tm_mday = v.tm_mday,
                        .tm_hour = v.tm_hour, .tm_min = v.tm_min, .tm_sec = v.tm_sec };
    return out;
}

psa_status_t mbedtls_psa_external_get_random(mbedtls_psa_external_random_context_t *c, uint8_t *out, size_t size, size_t *length) {
    (void)c;
    if (!random_ready()) return PSA_ERROR_INSUFFICIENT_ENTROPY;
    random_bytes(out, size);
    *length = size;
    return PSA_SUCCESS;
}

/* ---- certificates ---- */
/* With them, what the last servers gave that they were good enough for: a second connection to one is
 * then made without checking its certificate again. Only in memory. */
enum { KNOWN = 12 };
struct known { char host[96]; uint32_t used; mbedtls_ssl_session session; };
struct certificates { mp_obj_base_t base; mbedtls_x509_crt *chain; struct known *known[KNOWN]; uint32_t uses;
    bool pinned, was_seen; uint8_t pin[32], seen[32]; };  /* SHA-256 of the only certificate that is good, whoever made it; and of the last one that came */
static void forget_known(struct certificates *c, int i) {
    if (!c->known[i]) return;
    mbedtls_ssl_session_free(&c->known[i]->session);
    tls_free(c->known[i]);
    c->known[i] = NULL;
}
static int find_known(struct certificates *c, const char *host) {
    for (int i = 0; i < KNOWN; i++) if (c->known[i] && !strcmp(c->known[i]->host, host)) return i;
    return -1;
}
static void remember(struct certificates *c, mbedtls_ssl_context *ssl) {
    const char *host = mbedtls_ssl_get_hostname(ssl);
    if (!c || !host || strlen(host) >= sizeof c->known[0]->host) return;
    struct known *k = tls_calloc(1, sizeof *k);
    if (!k) return;
    mbedtls_ssl_session_init(&k->session);
    if (mbedtls_ssl_get_session(ssl, &k->session)) { mbedtls_ssl_session_free(&k->session); tls_free(k); return; }
    strcpy(k->host, host);
    k->used = ++c->uses;
    int at = find_known(c, host);
    if (at < 0) { at = 0; for (int i = 0; i < KNOWN; i++) { if (!c->known[i]) { at = i; break; } if (c->known[i]->used < c->known[at]->used) at = i; } }
    forget_known(c, at);
    c->known[at] = k;
}

static MP_NORETURN void fail(const mp_obj_type_t *type, const char *text, int code) {
    vstr_t v;
    vstr_init(&v, 64);
    vstr_add_str(&v, text);
    if (code) vstr_printf(&v, " (-0x%x)", -code);
    mp_obj_t args[2] = { MP_OBJ_NEW_SMALL_INT(1), mp_obj_new_str_from_vstr(&v) };
    nlr_raise(mp_obj_new_exception_args(type, 2, args));
}

/* Notes which certificate a server has; the decision is made elsewhere. */
static int look_at(void *data, mbedtls_x509_crt *crt, int depth, uint32_t *flags) {
    struct certificates *c = data;
    size_t n;
    (void)flags;
    if (!depth) c->was_seen = psa_hash_compute(PSA_ALG_SHA_256, crt->raw.p, crt->raw.len, c->seen, sizeof c->seen, &n) == PSA_SUCCESS;
    return 0;
}

/* Certificates(pem, pin=None): those to trust, as in a .pem file. pin: the fingerprint, 32 bytes, of the only one that is good */
static mp_obj_t certificates_make_new(const mp_obj_type_t *type, size_t n, size_t n_kw, const mp_obj_t *args) {
    mp_arg_check_num(n, n_kw, 1, 2, false);
    size_t size, pin_size = 0;
    const char *pin = n > 1 && args[1] != mp_const_none ? mp_obj_str_get_data(args[1], &pin_size) : NULL;
    if (pin && pin_size != 32) mp_raise_ValueError(MP_ERROR_TEXT("a fingerprint has 32 bytes"));
    const char *pem = mp_obj_str_get_data(args[0], &size);     /* ends with a 0, which has to be counted */
    struct certificates *c = mp_obj_malloc_with_finaliser(struct certificates, type);
    c->chain = NULL;
    memset(c->known, 0, sizeof c->known);
    c->uses = 0;
    c->was_seen = false;
    c->pinned = pin != NULL;
    if (pin) memcpy(c->pin, pin, 32);
    if (psa_crypto_init() != PSA_SUCCESS || !(c->chain = tls_calloc(1, sizeof *c->chain))) mp_raise_type(&mp_type_MemoryError);
    mbedtls_x509_crt_init(c->chain);
    int r = mbedtls_x509_crt_parse(c->chain, (const unsigned char *)pem, size + 1);
    if (r < 0 || !c->chain->version) fail(&planpi_type_SSLError, "no usable certificates", r < 0 ? r : 0);
    return MP_OBJ_FROM_PTR(c);
}

static mp_obj_t certificates_del(mp_obj_t self) {
    struct certificates *c = MP_OBJ_TO_PTR(self);
    if (c->chain) { mbedtls_x509_crt_free(c->chain); tls_free(c->chain); }
    c->chain = NULL;
    for (int i = 0; i < KNOWN; i++) forget_known(c, i);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(certificates_del_obj, certificates_del);
/* seen(): the fingerprint of the certificate that the last server had; None: it needed to show none */
static mp_obj_t certificates_seen(mp_obj_t self) {
    struct certificates *c = MP_OBJ_TO_PTR(self);
    return c->was_seen ? mp_obj_new_bytes(c->seen, sizeof c->seen) : mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(certificates_seen_obj, certificates_seen);
static const mp_rom_map_elem_t certificates_locals_table[] = { { MP_ROM_QSTR(MP_QSTR_seen), MP_ROM_PTR(&certificates_seen_obj) }, { MP_ROM_QSTR(MP_QSTR___del__), MP_ROM_PTR(&certificates_del_obj) } };
static MP_DEFINE_CONST_DICT(certificates_locals, certificates_locals_table);
static MP_DEFINE_CONST_OBJ_TYPE(type_certificates, MP_QSTR_Certificates, MP_TYPE_FLAG_NONE,
    make_new, certificates_make_new, locals_dict, &certificates_locals);

/* ---- a certificate of our own, for those who connect to us ---- */
struct identity { mp_obj_base_t base; bool there; mbedtls_x509_crt crt; mbedtls_pk_context key; mbedtls_ssl_ticket_context tickets; };

/* Identity(certificate, key): both as make_certificate() gives them */
static mp_obj_t identity_make_new(const mp_obj_type_t *type, size_t n, size_t n_kw, const mp_obj_t *args) {
    mp_arg_check_num(n, n_kw, 2, 2, false);
    size_t crt_size, key_size;
    const unsigned char *crt = (const unsigned char *)mp_obj_str_get_data(args[0], &crt_size), *key = (const unsigned char *)mp_obj_str_get_data(args[1], &key_size);
    if (psa_crypto_init() != PSA_SUCCESS) mp_raise_type(&mp_type_MemoryError);
    struct identity *i = mp_obj_malloc_with_finaliser(struct identity, type);
    mbedtls_x509_crt_init(&i->crt);
    mbedtls_pk_init(&i->key);
    mbedtls_ssl_ticket_init(&i->tickets);
    i->there = true;
    int r = mbedtls_x509_crt_parse_der(&i->crt, crt, crt_size);
    if (!r) r = mbedtls_pk_parse_key(&i->key, key, key_size, NULL, 0);
    if (!r) r = mbedtls_pk_check_pair(&i->crt.pk, &i->key);
    if (r) fail(&planpi_type_SSLError, "no usable certificate", r);
    while (!random_ready()) mp_hal_delay_ms(20);
    r = mbedtls_ssl_ticket_setup(&i->tickets, PSA_ALG_CHACHA20_POLY1305, PSA_KEY_TYPE_CHACHA20, 256, 86400);
    if (r) fail(&planpi_type_SSLError, "no usable certificate", r);
    return MP_OBJ_FROM_PTR(i);
}

static mp_obj_t identity_del(mp_obj_t self) {
    struct identity *i = MP_OBJ_TO_PTR(self);
    if (!i->there) return mp_const_none;
    i->there = false;
    mbedtls_ssl_ticket_free(&i->tickets);
    mbedtls_pk_free(&i->key);
    mbedtls_x509_crt_free(&i->crt);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(identity_del_obj, identity_del);
static const mp_rom_map_elem_t identity_locals_table[] = { { MP_ROM_QSTR(MP_QSTR___del__), MP_ROM_PTR(&identity_del_obj) } };
static MP_DEFINE_CONST_DICT(identity_locals, identity_locals_table);
static MP_DEFINE_CONST_OBJ_TYPE(type_identity, MP_QSTR_Identity, MP_TYPE_FLAG_NONE, make_new, identity_make_new, locals_dict, &identity_locals);

/* make_certificate(name): (certificate, key), new ones, that nobody else has signed */
static mp_obj_t make_certificate(mp_obj_t name_in) {
    char subject[80] = "CN=";
    const char *name = mp_obj_str_get_str(name_in);
    for (const char *c = name; *c; c++) if (!((*c | 32) >= 'a' && (*c | 32) <= 'z') && !(*c >= '0' && *c <= '9') && *c != '.' && *c != '-') mp_raise_ValueError(MP_ERROR_TEXT("no such name"));
    if (!*name || strlen(name) > 60) mp_raise_ValueError(MP_ERROR_TEXT("no such name"));
    strcpy(subject + 3, name);
    while (!random_ready()) mp_hal_delay_ms(20);
    if (psa_crypto_init() != PSA_SUCCESS) mp_raise_type(&mp_type_MemoryError);
    unsigned char serial[16], crt[700], secret[200];
    random_bytes(serial, sizeof serial);
    serial[0] = (serial[0] & 0x7f) | 0x40;      /* positive, and always as long */
    psa_key_attributes_t a = PSA_KEY_ATTRIBUTES_INIT;
    psa_set_key_type(&a, PSA_KEY_TYPE_ECC_KEY_PAIR(PSA_ECC_FAMILY_SECP_R1));
    psa_set_key_bits(&a, 256);
    psa_set_key_usage_flags(&a, PSA_KEY_USAGE_SIGN_HASH | PSA_KEY_USAGE_SIGN_MESSAGE | PSA_KEY_USAGE_EXPORT | PSA_KEY_USAGE_COPY);
    psa_set_key_algorithm(&a, PSA_ALG_ECDSA(PSA_ALG_ANY_HASH));
    mbedtls_svc_key_id_t id;
    if (psa_generate_key(&a, &id) != PSA_SUCCESS) fail(&planpi_type_SSLError, "no key could be made", 0);
    mbedtls_pk_context key;
    mbedtls_x509write_cert w;
    mbedtls_pk_init(&key);
    mbedtls_x509write_crt_init(&w);
    int crt_size = 0, key_size = 0, r = mbedtls_pk_copy_from_psa(id, &key);
    if (!r) {
        mbedtls_x509write_crt_set_version(&w, MBEDTLS_X509_CRT_VERSION_3);
        mbedtls_x509write_crt_set_md_alg(&w, MBEDTLS_MD_SHA256);
        mbedtls_x509write_crt_set_subject_key(&w, &key);
        mbedtls_x509write_crt_set_issuer_key(&w, &key);
        r = mbedtls_x509write_crt_set_serial_raw(&w, serial, sizeof serial);
    }
    if (!r) r = mbedtls_x509write_crt_set_validity(&w, "20200101000000", "20491231235959");
    if (!r) r = mbedtls_x509write_crt_set_subject_name(&w, subject);
    if (!r) r = mbedtls_x509write_crt_set_issuer_name(&w, subject);
    if (!r) r = mbedtls_x509write_crt_set_basic_constraints(&w, 0, -1);
    if (!r) crt_size = mbedtls_x509write_crt_der(&w, crt, sizeof crt);      /* both are written at the end */
    if (crt_size < 0) r = crt_size;
    if (!r) key_size = mbedtls_pk_write_key_der(&key, secret, sizeof secret);
    if (key_size < 0) r = key_size;
    mbedtls_x509write_crt_free(&w);
    mbedtls_pk_free(&key);
    psa_destroy_key(id);
    if (r) { mbedtls_platform_zeroize(secret, sizeof secret); fail(&planpi_type_SSLError, "no certificate could be made", r); }
    mp_obj_t out[2] = { mp_obj_new_bytes(crt + sizeof crt - crt_size, crt_size), mp_obj_new_bytes(secret + sizeof secret - key_size, key_size) };
    mbedtls_platform_zeroize(secret, sizeof secret);
    return mp_obj_new_tuple(2, out);
}
static MP_DEFINE_CONST_FUN_OBJ_1(make_certificate_obj, make_certificate);

/* ---- connections ---- */
struct state { mbedtls_ssl_context ssl; mbedtls_ssl_config conf; int handle; const char *alpn[2]; char protocol[32]; };
struct tls {
    mp_obj_base_t base;
    struct socket *socket;
    struct certificates *certificates;          /* kept, since conf points to them */
    mp_obj_t keys;                              /* those that others may come with; or NULL */
    mp_obj_t who;                               /* the name of the one that was used */
    struct state *state;                        /* NULL when closed */
    size_t unsent;                              /* so much was encrypted already when a write had to wait */
    bool finished;                              /* the other side has told that */
    bool broken, ended;                         /* ended: the other side was told that nothing more comes */
    struct identity *identity;                  /* kept, too */
};
static const mp_obj_type_t type_tls;

static int bio_send(void *c, const unsigned char *data, size_t size) {
    int r = net_send(((struct state *)c)->handle, data, size);
    return r == NET_AGAIN ? MBEDTLS_ERR_SSL_WANT_WRITE : r < 0 ? MBEDTLS_ERR_SSL_CONN_EOF : r;
}

static int bio_receive(void *c, unsigned char *data, size_t size) {
    uint32_t ip;
    uint16_t port;
    int r = net_receive(((struct state *)c)->handle, data, size, false, &ip, &port);
    return r == NET_AGAIN ? MBEDTLS_ERR_SSL_WANT_READ : r < 0 ? MBEDTLS_ERR_SSL_CONN_EOF : r;
}

static void tls_free_state(struct tls *t) {
    struct state *s = t->state;
    t->state = NULL;
    if (!s) return;
    mbedtls_ssl_free(&s->ssl);
    mbedtls_ssl_config_free(&s->conf);
    tls_free(s);
}

/* What to do with a result: true: try again, after having waited. */
static bool again(struct tls *t, int r, uint32_t start, int *error) {
    if (r == MBEDTLS_ERR_SSL_RECEIVED_NEW_SESSION_TICKET) { remember(t->certificates, &t->state->ssl); return true; }
    if (r != MBEDTLS_ERR_SSL_WANT_READ && r != MBEDTLS_ERR_SSL_WANT_WRITE) return false;
    if (planpi_socket_wait(t->socket, r == MBEDTLS_ERR_SSL_WANT_READ ? NET_READABLE : NET_WRITABLE, start)) return true;
    *error = t->socket->timeout ? NET_TIMEOUT : NET_AGAIN;
    return false;
}

static const char *refusal(uint32_t flags) {
    if (flags & MBEDTLS_X509_BADCERT_CN_MISMATCH) return "certificate is for another host";
    if (flags & MBEDTLS_X509_BADCERT_EXPIRED) return "certificate has expired";
    if (flags & MBEDTLS_X509_BADCERT_FUTURE) return "certificate is not yet valid";
    if (flags & MBEDTLS_X509_BADCERT_NOT_TRUSTED) return "certificate is not from anyone trusted";
    return "certificate is not acceptable";
}

/* The kinds of encryption to offer, the best first. Without the CPU's help ChaCha20 is much faster than AES. */
static const int *suites(void) {
    static int own[64];
    uint32_t a = 1, b, c, d;
    asm volatile("cpuid" : "+a"(a), "=b"(b), "=c"(c), "=d"(d));
    const int *all = mbedtls_ssl_list_ciphersuites();
    if (c >> 25 & 1) return all;
    size_t n = 0;
    for (int chacha = 1; chacha >= 0; chacha--)
        for (const int *s = all; *s && n < MP_ARRAY_SIZE(own) - 1; s++)
            if ((strstr(mbedtls_ssl_get_ciphersuite_name(*s), "CHACHA") != NULL) == chacha) own[n++] = *s;
    own[n] = 0;
    return own;
}

static struct tls *new_tls(mp_obj_t socket) {
    if (!mp_obj_is_type(socket, &planpi_type_socket)) mp_raise_TypeError(MP_ERROR_TEXT("a socket is needed"));
    while (!random_ready()) mp_hal_delay_ms(20);    /* just started, on a CPU without a generator */
    if (psa_crypto_init() != PSA_SUCCESS) mp_raise_type(&mp_type_MemoryError);
    struct tls *t = mp_obj_malloc_with_finaliser(struct tls, &type_tls);
    t->socket = MP_OBJ_TO_PTR(socket);
    t->certificates = NULL;
    t->keys = MP_OBJ_NULL;
    t->who = mp_const_none;
    t->broken = t->ended = t->finished = false;
    t->identity = NULL;
    t->unsent = 0;
    t->state = NULL;
    struct state *s = t->state = tls_calloc(1, sizeof *s);
    if (!s) mp_raise_type(&mp_type_MemoryError);
    mbedtls_ssl_init(&s->ssl);
    mbedtls_ssl_config_init(&s->conf);
    s->handle = t->socket->handle;
    return t;
}

static MP_NORETURN void not_secure(int r) {
    if (r == MBEDTLS_ERR_SSL_ALLOC_FAILED || r == MBEDTLS_ERR_X509_ALLOC_FAILED) mp_raise_type(&mp_type_MemoryError);
    fail(&planpi_type_SSLError, "no secure connection", r);
}

/* wrap(socket, host, certificates, protocol): certificates None: anybody is trusted. protocol: what will be
 * spoken, such as "http/1.1", or None to say nothing: some servers refuse one that isn't theirs. */
static mp_obj_t tls_wrap(size_t n_args, const mp_obj_t *args) {
    (void)n_args;
    mp_obj_t socket = args[0], host_in = args[1], trusted = args[2];
    const char *protocol = args[3] == mp_const_none ? NULL : mp_obj_str_get_str(args[3]);
    if (protocol && (!*protocol || strlen(protocol) >= sizeof ((struct state *)0)->protocol)) mp_raise_ValueError(MP_ERROR_TEXT("no such protocol"));
    if (trusted != mp_const_none && !mp_obj_is_type(trusted, &type_certificates)) mp_raise_TypeError(MP_ERROR_TEXT("Certificates are needed"));
    const char *host = host_in == mp_const_none ? NULL : mp_obj_str_get_str(host_in);
    if (!host && trusted != mp_const_none) mp_raise_ValueError(MP_ERROR_TEXT("check_hostname requires server_hostname"));
    struct tls *t = new_tls(socket);
    struct state *s = t->state;
    t->certificates = trusted == mp_const_none ? NULL : MP_OBJ_TO_PTR(trusted);
    int r = mbedtls_ssl_config_defaults(&s->conf, MBEDTLS_SSL_IS_CLIENT, MBEDTLS_SSL_TRANSPORT_STREAM, MBEDTLS_SSL_PRESET_DEFAULT);
    if (t->certificates && t->certificates->chain) mbedtls_ssl_conf_ca_chain(&s->conf, t->certificates->chain, NULL);
    bool pinned = t->certificates && t->certificates->pinned;
    mbedtls_ssl_conf_authmode(&s->conf, trusted == mp_const_none ? MBEDTLS_SSL_VERIFY_NONE : pinned ? MBEDTLS_SSL_VERIFY_OPTIONAL : MBEDTLS_SSL_VERIFY_REQUIRED);
    if (t->certificates) { t->certificates->was_seen = false; mbedtls_ssl_conf_verify(&s->conf, look_at, t->certificates); }
    mbedtls_ssl_conf_ciphersuites(&s->conf, suites());
    if (protocol) s->alpn[0] = strcpy(s->protocol, protocol);
    if (!r && protocol) r = mbedtls_ssl_conf_alpn_protocols(&s->conf, s->alpn);
    if (!r) r = mbedtls_ssl_setup(&s->ssl, &s->conf);
    if (!r) r = mbedtls_ssl_set_hostname(&s->ssl, host);
    int known = t->certificates && host ? find_known(t->certificates, host) : -1;
    if (!r && known >= 0) { t->certificates->known[known]->used = ++t->certificates->uses; mbedtls_ssl_set_session(&s->ssl, &t->certificates->known[known]->session); }
    if (!r) {
        mbedtls_ssl_set_bio(&s->ssl, s, bio_send, bio_receive, NULL);
        uint32_t start = uptime_ticks();
        int error = 0;
        do r = mbedtls_ssl_handshake(&s->ssl); while (r && again(t, r, start, &error));
        if (error) { tls_free_state(t); planpi_raise_net(error); }
    }
    if (!r && pinned && (t->certificates->was_seen ? memcmp(t->certificates->seen, t->certificates->pin, 32) != 0 : known < 0)) {
        tls_free_state(t);                      /* nothing was sent yet. Without one, it knows the secret of a connection that had the right one */
        fail(&planpi_type_SSLCertVerificationError, "certificate is another one than before", 0);
    }
    if (r && known >= 0) forget_known(t->certificates, known);      /* the next time from the start */
    if (r) {
        uint32_t flags = mbedtls_ssl_get_verify_result(&s->ssl);
        bool about_certificate = r == MBEDTLS_ERR_X509_CERT_VERIFY_FAILED;
        tls_free_state(t);
        if (about_certificate) fail(&planpi_type_SSLCertVerificationError, refusal(flags), 0);
        not_secure(r);
    }
    if (mbedtls_ssl_get_version_number(&s->ssl) == MBEDTLS_SSL_VERSION_TLS1_2) remember(t->certificates, &s->ssl);
    return MP_OBJ_FROM_PTR(t);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(wrap_obj, 4, 4, tls_wrap);

/* ---- connections between two that know the same key: no certificates, TLS 1.3 only, and with a
 * new secret for each, so that who learns the key later can't read what was sent before ---- */
#define KEY_SIZE 32

static int find_key(void *c, mbedtls_ssl_context *ssl, const unsigned char *name, size_t size) {
    struct tls *t = c;
    size_t n;
    mp_obj_t *items;
    mp_obj_get_array(t->keys, &n, &items);
    for (size_t i = 0; i < n; i++) {            /* tls_meet has seen that they are pairs of bytes */
        mp_obj_t *pair;
        mp_obj_get_array_fixed_n(items[i], 2, &pair);
        size_t name_size, key_size;
        const char *known = mp_obj_str_get_data(pair[0], &name_size), *key = mp_obj_str_get_data(pair[1], &key_size);
        if (name_size != size || memcmp(known, name, size)) continue;
        t->who = pair[0];
        return mbedtls_ssl_set_hs_psk(ssl, (const unsigned char *)key, key_size);
    }
    return MBEDTLS_ERR_SSL_UNKNOWN_IDENTITY;
}

/* meet(socket, keys, waits): keys: a tuple of pairs, the name of a key and the key itself, 32 bytes.
 * waits: this side was connected to, and takes any of the keys; else it shows the only one. It
 * returns at once: handshake() goes on with it. */
static mp_obj_t tls_meet(mp_obj_t socket, mp_obj_t keys, mp_obj_t waits_in) {
    bool waits = mp_obj_is_true(waits_in);
    size_t n, name_size = 0, key_size = 0;
    mp_obj_t *items;
    const char *name = NULL, *key = NULL;
    if (!mp_obj_is_type(keys, &mp_type_tuple)) mp_raise_TypeError(MP_ERROR_TEXT("a tuple is needed"));
    mp_obj_get_array(keys, &n, &items);
    if (!n || (!waits && n > 1)) mp_raise_ValueError(MP_ERROR_TEXT("a key is needed"));
    for (size_t i = 0; i < n; i++) {
        mp_obj_t *pair;
        if (!mp_obj_is_type(items[i], &mp_type_tuple)) mp_raise_TypeError(MP_ERROR_TEXT("a tuple is needed"));
        mp_obj_get_array_fixed_n(items[i], 2, &pair);
        name = mp_obj_str_get_data(pair[0], &name_size);
        key = mp_obj_str_get_data(pair[1], &key_size);
        if (!name_size || name_size > 64 || key_size != KEY_SIZE) mp_raise_ValueError(MP_ERROR_TEXT("a key has 32 bytes"));
    }
    struct tls *t = new_tls(socket);
    struct state *s = t->state;
    t->keys = keys;
    int r = mbedtls_ssl_config_defaults(&s->conf, waits ? MBEDTLS_SSL_IS_SERVER : MBEDTLS_SSL_IS_CLIENT, MBEDTLS_SSL_TRANSPORT_STREAM, MBEDTLS_SSL_PRESET_DEFAULT);
    mbedtls_ssl_conf_min_tls_version(&s->conf, MBEDTLS_SSL_VERSION_TLS1_3);
    mbedtls_ssl_conf_max_tls_version(&s->conf, MBEDTLS_SSL_VERSION_TLS1_3);
    mbedtls_ssl_conf_tls13_key_exchange_modes(&s->conf, MBEDTLS_SSL_TLS1_3_KEY_EXCHANGE_MODE_PSK_EPHEMERAL);
    mbedtls_ssl_conf_ciphersuites(&s->conf, suites());
    if (waits) mbedtls_ssl_conf_psk_cb(&s->conf, find_key, t);
    else if (!r) r = mbedtls_ssl_conf_psk(&s->conf, (const unsigned char *)key, key_size, (const unsigned char *)name, name_size);
    if (!r) r = mbedtls_ssl_setup(&s->ssl, &s->conf);
    if (!r && !waits) r = mbedtls_ssl_set_hostname(&s->ssl, NULL);
    if (r) { tls_free_state(t); not_secure(r); }
    mbedtls_ssl_set_bio(&s->ssl, s, bio_send, bio_receive, NULL);
    return MP_OBJ_FROM_PTR(t);
}
static MP_DEFINE_CONST_FUN_OBJ_3(meet_obj, tls_meet);

/* serve(socket, identity): the other side has connected to us. It returns at once: handshake() goes on with it. */
static mp_obj_t tls_serve(mp_obj_t socket, mp_obj_t identity_in) {
    if (!mp_obj_is_type(identity_in, &type_identity)) mp_raise_TypeError(MP_ERROR_TEXT("an Identity is needed"));
    struct identity *i = MP_OBJ_TO_PTR(identity_in);
    struct tls *t = new_tls(socket);
    struct state *s = t->state;
    t->identity = i;
    int r = mbedtls_ssl_config_defaults(&s->conf, MBEDTLS_SSL_IS_SERVER, MBEDTLS_SSL_TRANSPORT_STREAM, MBEDTLS_SSL_PRESET_DEFAULT);
    mbedtls_ssl_conf_ciphersuites(&s->conf, suites());
    if (!r) r = mbedtls_ssl_conf_own_cert(&s->conf, &i->crt, &i->key);
    mbedtls_ssl_conf_session_tickets_cb(&s->conf, mbedtls_ssl_ticket_write, mbedtls_ssl_ticket_parse, &i->tickets);
    if (!r) r = mbedtls_ssl_setup(&s->ssl, &s->conf);
    if (r) { tls_free_state(t); not_secure(r); }
    mbedtls_ssl_set_bio(&s->ssl, s, bio_send, bio_receive, NULL);
    return MP_OBJ_FROM_PTR(t);
}
static MP_DEFINE_CONST_FUN_OBJ_2(serve_obj, tls_serve);

/* handshake(): goes on with it as far as it can without waiting. True: done; False: more has to arrive */
static mp_obj_t tls_handshake(mp_obj_t self) {
    struct tls *t = MP_OBJ_TO_PTR(self);
    if (!t->state || t->broken) mp_raise_OSError(MP_EBADF);
    int r = mbedtls_ssl_handshake(&t->state->ssl);
    if (r == MBEDTLS_ERR_SSL_WANT_READ || r == MBEDTLS_ERR_SSL_WANT_WRITE) return mp_const_false;
    if (r) t->broken = true;
    if (r == MBEDTLS_ERR_SSL_CONN_EOF || r == MBEDTLS_ERR_SSL_PEER_CLOSE_NOTIFY) mp_raise_OSError(MP_ECONNRESET);
    if (r) not_secure(r);
    return mp_const_true;
}
static MP_DEFINE_CONST_FUN_OBJ_1(tls_handshake_obj, tls_handshake);

static mp_uint_t tls_read(mp_obj_t self, void *buf, mp_uint_t size, int *errcode) {
    struct tls *t = MP_OBJ_TO_PTR(self);
    uint32_t start = uptime_ticks();
    int r, error = 0;
    if (!size || (t->state && t->finished)) return 0;
    do {
        if (!t->state || t->broken) { *errcode = MP_EBADF; return MP_STREAM_ERROR; }
        r = mbedtls_ssl_read(&t->state->ssl, buf, size);
    } while (r < 0 && again(t, r, start, &error));
    if (r >= 0) return r;
    if (r == MBEDTLS_ERR_SSL_PEER_CLOSE_NOTIFY) { t->finished = true; return 0; }
    if (!error) t->broken = true;
    *errcode = error ? -error : r == MBEDTLS_ERR_SSL_CONN_EOF ? MP_ECONNRESET : MP_EIO;
    return MP_STREAM_ERROR;
}

static mp_uint_t tls_write(mp_obj_t self, const void *buf, mp_uint_t size, int *errcode) {
    struct tls *t = MP_OBJ_TO_PTR(self);
    uint32_t start = uptime_ticks();
    int r, error = 0;
    if (!size) return 0;
    if (t->unsent && size > t->unsent) size = t->unsent;    /* the same data once more, as it has to be */
    do {
        if (!t->state || t->broken) { *errcode = MP_EBADF; return MP_STREAM_ERROR; }
        r = mbedtls_ssl_write(&t->state->ssl, buf, size);
    } while (r < 0 && again(t, r, start, &error));
    if (r >= 0) { t->unsent = 0; return r; }
    if (error == NET_AGAIN && r == MBEDTLS_ERR_SSL_WANT_WRITE && mbedtls_ssl_is_handshake_over(&t->state->ssl)) {
        int most = mbedtls_ssl_get_max_out_record_payload(&t->state->ssl);
        if (most > 0) {
            t->unsent = size < (size_t)most ? size : (size_t)most;
            *errcode = MP_EAGAIN;
            return MP_STREAM_ERROR;
        }
    }
    t->broken = true;                           /* half a record may be on its way */
    *errcode = error ? -error : r == MBEDTLS_ERR_SSL_CONN_EOF ? MP_ECONNRESET : MP_EIO;
    return MP_STREAM_ERROR;
}

static mp_uint_t tls_ioctl(mp_obj_t self, mp_uint_t request, uintptr_t arg, int *errcode) {
    struct tls *t = MP_OBJ_TO_PTR(self);
    if (request == MP_STREAM_CLOSE) {
        if (t->state && !t->broken && !t->ended) mbedtls_ssl_close_notify(&t->state->ssl);
        tls_free_state(t);
        return mp_get_stream(MP_OBJ_FROM_PTR(t->socket))->ioctl(MP_OBJ_FROM_PTR(t->socket), request, arg, errcode);
    }
    if (request == MP_STREAM_POLL) {
        if (!t->state) return MP_STREAM_POLL_NVAL;
        mp_uint_t r = net_ready(t->socket->handle, arg);
        if (t->finished) return r | (arg & MP_STREAM_POLL_RD);
        if (arg & MP_STREAM_POLL_RD && !t->broken && (r & MP_STREAM_POLL_RD || mbedtls_ssl_check_pending(&t->state->ssl))) {
            int n;                              /* what came may be only for the encryption itself, such as a ticket */
            while ((n = mbedtls_ssl_read(&t->state->ssl, NULL, 0)) == MBEDTLS_ERR_SSL_RECEIVED_NEW_SESSION_TICKET) remember(t->certificates, &t->state->ssl);
            if (n == MBEDTLS_ERR_SSL_WANT_READ || n == MBEDTLS_ERR_SSL_WANT_WRITE) r &= ~MP_STREAM_POLL_RD;
            else r |= MP_STREAM_POLL_RD;
            if (n == MBEDTLS_ERR_SSL_PEER_CLOSE_NOTIFY) t->finished = true;      /* it says so only once */
            if (n < 0 && n != MBEDTLS_ERR_SSL_WANT_READ && n != MBEDTLS_ERR_SSL_WANT_WRITE && n != MBEDTLS_ERR_SSL_PEER_CLOSE_NOTIFY) t->broken = true;
        }
        return r;
    }
    *errcode = MP_EINVAL;
    return MP_STREAM_ERROR;
}

/* end(): tells the other side that this was all, so that it can't take a cut connection for the end of a file. It can still be read. */
static mp_obj_t tls_end(mp_obj_t self) {
    struct tls *t = MP_OBJ_TO_PTR(self);
    uint32_t start = uptime_ticks();
    int r, error = 0;
    if (t->ended) return mp_const_none;
    do {
        if (!t->state || t->broken) mp_raise_OSError(MP_EBADF);
        r = mbedtls_ssl_close_notify(&t->state->ssl);
    } while (r && again(t, r, start, &error));
    if (error == NET_AGAIN) mp_raise_OSError(MP_EAGAIN);        /* to be called again */
    if (r) { t->broken = true; mp_raise_OSError(error ? -error : MP_ECONNRESET); }
    t->ended = true;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(tls_end_obj, tls_end);

/* who(): the name of the key that the other side has shown to know; None before the handshake is done */
static mp_obj_t tls_who(mp_obj_t self) {
    struct tls *t = MP_OBJ_TO_PTR(self);
    return t->state && !t->broken && mbedtls_ssl_is_handshake_over(&t->state->ssl) ? t->who : mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(tls_who_obj, tls_who);

static mp_obj_t tls_version(mp_obj_t self) {
    struct tls *t = MP_OBJ_TO_PTR(self);
    if (!t->state) return mp_const_none;
    const char *v = mbedtls_ssl_get_version(&t->state->ssl);
    return mp_obj_new_str(v, strlen(v));
}
static MP_DEFINE_CONST_FUN_OBJ_1(tls_version_obj, tls_version);

static mp_obj_t tls_cipher(mp_obj_t self) {
    struct tls *t = MP_OBJ_TO_PTR(self);
    const char *v = t->state ? mbedtls_ssl_get_ciphersuite(&t->state->ssl) : NULL;
    return v ? mp_obj_new_str(v, strlen(v)) : mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(tls_cipher_obj, tls_cipher);

/* Only frees memory: the socket may be gone already. */
static mp_obj_t tls_del(mp_obj_t self) { tls_free_state(MP_OBJ_TO_PTR(self)); return mp_const_none; }
static MP_DEFINE_CONST_FUN_OBJ_1(tls_del_obj, tls_del);

static const mp_rom_map_elem_t tls_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_read), MP_ROM_PTR(&mp_stream_read_obj) },
    { MP_ROM_QSTR(MP_QSTR_recv), MP_ROM_PTR(&mp_stream_read1_obj) },
    { MP_ROM_QSTR(MP_QSTR_readinto), MP_ROM_PTR(&mp_stream_readinto_obj) },
    { MP_ROM_QSTR(MP_QSTR_recv_into), MP_ROM_PTR(&mp_stream_readinto1_obj) },
    { MP_ROM_QSTR(MP_QSTR_readline), MP_ROM_PTR(&mp_stream_unbuffered_readline_obj) },
    { MP_ROM_QSTR(MP_QSTR_write), MP_ROM_PTR(&mp_stream_write_obj) },
    { MP_ROM_QSTR(MP_QSTR_send), MP_ROM_PTR(&mp_stream_write1_obj) },
    { MP_ROM_QSTR(MP_QSTR_sendall), MP_ROM_PTR(&mp_stream_write_obj) },
    { MP_ROM_QSTR(MP_QSTR_handshake), MP_ROM_PTR(&tls_handshake_obj) },
    { MP_ROM_QSTR(MP_QSTR_end), MP_ROM_PTR(&tls_end_obj) },
    { MP_ROM_QSTR(MP_QSTR_who), MP_ROM_PTR(&tls_who_obj) },
    { MP_ROM_QSTR(MP_QSTR_version), MP_ROM_PTR(&tls_version_obj) },
    { MP_ROM_QSTR(MP_QSTR_cipher), MP_ROM_PTR(&tls_cipher_obj) },
    { MP_ROM_QSTR(MP_QSTR_close), MP_ROM_PTR(&mp_stream_close_obj) },
    { MP_ROM_QSTR(MP_QSTR___del__), MP_ROM_PTR(&tls_del_obj) },
};
static MP_DEFINE_CONST_DICT(tls_locals, tls_locals_table);
static const mp_stream_p_t tls_stream = { .read = tls_read, .write = tls_write, .ioctl = tls_ioctl };
static MP_DEFINE_CONST_OBJ_TYPE(type_tls, MP_QSTR_Connection, MP_TYPE_FLAG_NONE, protocol, &tls_stream, locals_dict, &tls_locals);

static const mp_rom_map_elem_t tls_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR__tls) },
    { MP_ROM_QSTR(MP_QSTR_wrap), MP_ROM_PTR(&wrap_obj) },
    { MP_ROM_QSTR(MP_QSTR_meet), MP_ROM_PTR(&meet_obj) },
    { MP_ROM_QSTR(MP_QSTR_serve), MP_ROM_PTR(&serve_obj) },
    { MP_ROM_QSTR(MP_QSTR_make_certificate), MP_ROM_PTR(&make_certificate_obj) },
    { MP_ROM_QSTR(MP_QSTR_Identity), MP_ROM_PTR(&type_identity) },
    { MP_ROM_QSTR(MP_QSTR_Certificates), MP_ROM_PTR(&type_certificates) },
    { MP_ROM_QSTR(MP_QSTR_SSLError), MP_ROM_PTR(&planpi_type_SSLError) },
    { MP_ROM_QSTR(MP_QSTR_SSLCertVerificationError), MP_ROM_PTR(&planpi_type_SSLCertVerificationError) },
};
static MP_DEFINE_CONST_DICT(tls_globals, tls_globals_table);
const mp_obj_module_t tls_module = { .base = { &mp_type_module }, .globals = (mp_obj_dict_t *)&tls_globals };
MP_REGISTER_MODULE(MP_QSTR__tls, tls_module);
