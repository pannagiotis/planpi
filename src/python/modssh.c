/* The _ssh module: the cryptography of /lib/sshlib.py. AES, Poly1305, RSA and ECDSA are mbedTLS's, Curve25519 and
 * Ed25519 TweetNaCl's; the key files of OpenSSH need bcrypt_pbkdf, which is here. */
#define MBEDTLS_DECLARE_PRIVATE_IDENTIFIERS
#include "py/runtime.h"
#include "py/objstr.h"
#include "port.h"
#ifndef NO_QSTR
#include <psa/crypto.h>
#include <mbedtls/private/aes.h>
#include <mbedtls/private/gcm.h>
#include <mbedtls/private/chacha20.h>
#include <mbedtls/private/poly1305.h>
#endif
#include "blowfish.h"
#include "../../third_party/tweetnacl/tweetnacl.h"

extern void randombytes(unsigned char *to, unsigned long long n);
void randombytes(unsigned char *to, unsigned long long n) { random_bytes(to, n); }

static void wipe(void *p, size_t n) { memset(p, 0, n); asm volatile("" :: "r"(p) : "memory"); }

static const uint8_t *bytes(mp_obj_t in, size_t *size) {
    mp_buffer_info_t b;
    mp_get_buffer_raise(in, &b, MP_BUFFER_READ);
    *size = b.len;
    return b.buf;
}
static const uint8_t *exactly(mp_obj_t in, size_t size) {
    size_t n;
    const uint8_t *p = bytes(in, &n);
    if (n != size) mp_raise_msg_varg(&mp_type_ValueError, MP_ERROR_TEXT("%d bytes are needed"), (int)size);
    return p;
}

/* x25519(secret[, point]): without a point, the public half */
static mp_obj_t x25519(size_t n, const mp_obj_t *a) {
    uint8_t out[32];
    const uint8_t *secret = exactly(a[0], 32);
    if (n > 1) crypto_scalarmult(out, secret, exactly(a[1], 32)); else crypto_scalarmult_base(out, secret);
    mp_obj_t r = mp_obj_new_bytes(out, 32);
    wipe(out, 32);
    return r;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(x25519_obj, 1, 2, x25519);

/* new_key(): another pair for Ed25519, 64 bytes: the seed, and then the public half */
static mp_obj_t new_key(void) {
    uint8_t public[32], secret[64];
    crypto_sign_keypair(public, secret);
    mp_obj_t r = mp_obj_new_bytes(secret, 64);
    wipe(secret, 64);
    return r;
}
static MP_DEFINE_CONST_FUN_OBJ_0(new_key_obj, new_key);

static mp_obj_t sign(mp_obj_t secret, mp_obj_t message) {
    size_t n;
    const uint8_t *key = exactly(secret, 64), *m = bytes(message, &n);
    unsigned long long size;
    vstr_t v;
    vstr_init_len(&v, n + 64);
    crypto_sign((uint8_t *)v.buf, &size, m, n, key);
    v.len = 64;
    return mp_obj_new_bytes_from_vstr(&v);
}
static MP_DEFINE_CONST_FUN_OBJ_2(sign_obj, sign);

/* verify(kind, key, message, signature): kind: ed25519, rsa256, rsa512, p256, p384, p521 */
static mp_obj_t verify(size_t count, const mp_obj_t *a) {
    (void)count;
    const char *kind = mp_obj_str_get_str(a[0]);
    size_t key_size, n, size;
    const uint8_t *key = bytes(a[1], &key_size), *m = bytes(a[2], &n), *s = bytes(a[3], &size);
    if (!strcmp(kind, "ed25519")) {
        if (key_size != 32 || size != 64 || n > 1 << 20) return mp_const_false;
        vstr_t v, out;
        unsigned long long got;
        vstr_init_len(&v, n + 64);
        vstr_init_len(&out, n + 64);
        memcpy(v.buf, s, 64);
        memcpy(v.buf + 64, m, n);
        return mp_obj_new_bool(crypto_sign_open((uint8_t *)out.buf, &got, (uint8_t *)v.buf, n + 64, key) == 0);
    }
    psa_algorithm_t how;
    psa_key_attributes_t what = PSA_KEY_ATTRIBUTES_INIT;
    if (*kind == 'r') {
        how = PSA_ALG_RSA_PKCS1V15_SIGN(!strcmp(kind, "rsa512") ? PSA_ALG_SHA_512 : PSA_ALG_SHA_256);
        psa_set_key_type(&what, PSA_KEY_TYPE_RSA_PUBLIC_KEY);
    } else if (*kind == 'p') {
        how = PSA_ALG_ECDSA(kind[1] == '2' ? PSA_ALG_SHA_256 : kind[1] == '3' ? PSA_ALG_SHA_384 : PSA_ALG_SHA_512);
        psa_set_key_type(&what, PSA_KEY_TYPE_ECC_PUBLIC_KEY(PSA_ECC_FAMILY_SECP_R1));
        psa_set_key_bits(&what, kind[1] == '2' ? 256 : kind[1] == '3' ? 384 : 521);
    } else mp_raise_ValueError(MP_ERROR_TEXT("unknown kind of key"));
    if (psa_crypto_init() != PSA_SUCCESS) mp_raise_type(&mp_type_MemoryError);
    psa_set_key_usage_flags(&what, PSA_KEY_USAGE_VERIFY_MESSAGE);
    psa_set_key_algorithm(&what, how);
    psa_key_id_t id;
    if (psa_import_key(&what, key, key_size, &id) != PSA_SUCCESS) return mp_const_false;
    bool ok = psa_verify_message(id, how, m, n, s, size) == PSA_SUCCESS;
    psa_destroy_key(id);
    return mp_obj_new_bool(ok);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(verify_obj, 4, 4, verify);

/* aes_ctr(key, counter, data): for key files */
static mp_obj_t aes_ctr(mp_obj_t key_in, mp_obj_t iv_in, mp_obj_t data_in) {
    size_t n, size;
    const uint8_t *key = bytes(key_in, &size), *data = bytes(data_in, &n);
    uint8_t counter[16], block[16];
    memcpy(counter, exactly(iv_in, 16), 16);
    if (size != 16 && size != 32) mp_raise_ValueError(MP_ERROR_TEXT("wrong size of the key"));
    vstr_t v;
    vstr_init_len(&v, n);
    mbedtls_aes_context c;
    mbedtls_aes_init(&c);
    mbedtls_aes_setkey_enc(&c, key, size * 8);
    for (size_t i = 0; i < n; i++) {
        if (i % 16 == 0) {
            mbedtls_aes_crypt_ecb(&c, MBEDTLS_AES_ENCRYPT, counter, block);
            for (int k = 15; k >= 0 && !++counter[k]; k--) { }
        }
        v.buf[i] = data[i] ^ block[i % 16];
    }
    mbedtls_aes_free(&c);
    wipe(block, 16);
    return mp_obj_new_bytes_from_vstr(&v);
}
static MP_DEFINE_CONST_FUN_OBJ_3(aes_ctr_obj, aes_ctr);

/* ---- bcrypt_pbkdf, as OpenSSH and OpenBSD have it ---- */
struct blowfish { uint32_t p[18], s[4][256]; };

static void encrypt(const struct blowfish *b, uint32_t *l, uint32_t *r) {
    uint32_t x = *l, y = *r;
    for (int i = 0; i < 16; i += 2) {
        x ^= b->p[i];
        y ^= ((b->s[0][x >> 24] + b->s[1][x >> 16 & 255]) ^ b->s[2][x >> 8 & 255]) + b->s[3][x & 255];
        y ^= b->p[i + 1];
        x ^= ((b->s[0][y >> 24] + b->s[1][y >> 16 & 255]) ^ b->s[2][y >> 8 & 255]) + b->s[3][y & 255];
    }
    *l = y ^ b->p[17];
    *r = x ^ b->p[16];
}

static uint32_t word(const uint8_t from[64], int *at) {
    uint32_t w = 0;
    for (int i = 0; i < 4; i++, *at = (*at + 1) % 64) w = w << 8 | from[*at];
    return w;
}

static void expand(struct blowfish *b, const uint8_t *salt, const uint8_t key[64]) {      /* salt: 64 bytes, or NULL */
    int at = 0;
    uint32_t l = 0, r = 0;
    for (int i = 0; i < 18; i++) b->p[i] ^= word(key, &at);
    at = 0;
    for (int i = 0; i < 18 + 1024; i += 2) {
        uint32_t *to = i < 18 ? b->p + i : &b->s[0][0] + (i - 18);
        if (salt) { l ^= word(salt, &at); r ^= word(salt, &at); }
        encrypt(b, &l, &r);
        to[0] = l;
        to[1] = r;
    }
}

static void bcrypt_hash(struct blowfish *b, const uint8_t pass[64], const uint8_t salt[64], uint8_t out[32]) {
    uint32_t data[8];
    int at = 0;
    memcpy(b->p, pi_digits, sizeof b->p);
    memcpy(b->s, pi_digits + 18, sizeof b->s);
    expand(b, salt, pass);
    for (int i = 0; i < 64; i++) { expand(b, NULL, salt); expand(b, NULL, pass); }
    static const char text[65] = "OxychromaticBlowfishSwatDynamiteOxychromaticBlowfishSwatDynamite";
    for (int i = 0; i < 8; i++) data[i] = word((const uint8_t *)text, &at);
    for (int i = 0; i < 64; i++) for (int k = 0; k < 8; k += 2) encrypt(b, &data[k], &data[k + 1]);
    for (int i = 0; i < 32; i++) out[i] = data[i / 4] >> i % 4 * 8;
}

/* bcrypt_pbkdf(password, salt, rounds, size) */
static mp_obj_t bcrypt_pbkdf(size_t count, const mp_obj_t *a) {
    (void)count;
    size_t pass_size, salt_size;
    const uint8_t *pass = bytes(a[0], &pass_size), *salt = bytes(a[1], &salt_size);
    mp_int_t rounds = mp_obj_get_int(a[2]), size = mp_obj_get_int(a[3]);
    if (!pass_size || !salt_size || salt_size > 256 || rounds < 1 || rounds > 2000 || size < 1 || size > 1024) mp_raise_ValueError(MP_ERROR_TEXT("wrong numbers"));
    uint8_t secret[64], now[64], out[32], sum[32], salted[260];
    struct blowfish *b = m_new(struct blowfish, 1);
    vstr_t v;
    vstr_init_len(&v, size);
    crypto_hash(secret, pass, pass_size);
    memcpy(salted, salt, salt_size);
    int blocks = (size + 31) / 32;
    for (int block = 1; block <= blocks; block++) {
        for (int i = 0; i < 4; i++) salted[salt_size + i] = block >> (24 - i * 8);
        crypto_hash(now, salted, salt_size + 4);
        bcrypt_hash(b, secret, now, out);
        memcpy(sum, out, 32);
        for (int i = 1; i < rounds; i++) {
            crypto_hash(now, out, 32);
            bcrypt_hash(b, secret, now, out);
            for (int k = 0; k < 32; k++) sum[k] ^= out[k];
            mp_handle_pending(MP_HANDLE_PENDING_CALLBACKS_AND_EXCEPTIONS);
        }
        for (int i = 0; i < 32 && i * blocks + block - 1 < size; i++) v.buf[i * blocks + block - 1] = sum[i];
    }
    wipe(secret, sizeof secret);
    wipe(b, sizeof *b);
    return mp_obj_new_bytes_from_vstr(&v);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(bcrypt_pbkdf_obj, 4, 4, bcrypt_pbkdf);

/* ---- Cipher(name, key, iv): the packets of one direction ----
 * A packet: its length in 4 bytes, how much padding, what is in it, padding, 16 bytes that nobody else can make. */
#define PACKET_MAX 262144
struct cipher { mp_obj_base_t base; bool chacha; uint8_t key[64], iv[12]; mbedtls_gcm_context gcm; };

static mp_obj_t cipher_make_new(const mp_obj_type_t *type, size_t n, size_t n_kw, const mp_obj_t *a) {
    mp_arg_check_num(n, n_kw, 3, 3, false);
    const char *name = mp_obj_str_get_str(a[0]);
    int size = !strcmp(name, "chacha20-poly1305@openssh.com") ? 64 : !strcmp(name, "aes256-gcm@openssh.com") ? 32 : !strcmp(name, "aes128-gcm@openssh.com") ? 16 : 0;
    if (!size) mp_raise_ValueError(MP_ERROR_TEXT("unknown cipher"));
    const uint8_t *key = exactly(a[1], size), *iv = size == 64 ? NULL : exactly(a[2], 12);
    struct cipher *c = mp_obj_malloc(struct cipher, type);
    c->chacha = size == 64;
    mbedtls_gcm_init(&c->gcm);
    if (c->chacha) memcpy(c->key, key, 64);
    else {
        memcpy(c->iv, iv, 12);
        if (mbedtls_gcm_setkey(&c->gcm, MBEDTLS_CIPHER_ID_AES, key, size * 8)) mp_raise_type(&mp_type_MemoryError);
    }
    return MP_OBJ_FROM_PTR(c);
}

static void nonce_of(uint32_t number, uint8_t to[12]) {
    memset(to, 0, 12);
    for (int i = 0; i < 4; i++) to[8 + i] = number >> (24 - i * 8);
}
static void next_iv(struct cipher *c) { for (int i = 11; i >= 4 && !++c->iv[i]; i--) { } }

/* What proves that the encrypted packet is the other side's. */
static void tag_of(const struct cipher *c, const uint8_t nonce[12], const uint8_t *data, size_t size, uint8_t tag[16]) {
    uint8_t key[32] = { 0 };
    mbedtls_chacha20_crypt(c->key, nonce, 0, 32, key, key);
    mbedtls_poly1305_mac(key, data, size, tag);
    wipe(key, 32);
}

static uint32_t length_of(const uint8_t b[4]) { return (uint32_t)b[0] << 24 | b[1] << 16 | b[2] << 8 | b[3]; }

/* seal(number, payload[, steps]): the packet; its size is a multiple of steps, so that it says less about what is in it */
static mp_obj_t cipher_seal(size_t n, const mp_obj_t *a) {
    struct cipher *c = MP_OBJ_TO_PTR(a[0]);
    uint32_t number = mp_obj_get_int_truncated(a[1]);
    size_t size;
    const uint8_t *payload = bytes(a[2], &size);
    int steps = n > 3 ? mp_obj_get_int(a[3]) : 16;
    if (size > PACKET_MAX || steps < 16 || steps > 240 || steps % 16) mp_raise_ValueError(MP_ERROR_TEXT("wrong size"));
    int padding = steps - (1 + size) % steps;
    if (padding < 4) padding += steps;
    uint32_t length = 1 + size + padding;
    vstr_t v;
    vstr_init_len(&v, 4 + length + 16);
    uint8_t *p = (uint8_t *)v.buf, nonce[12];
    for (int i = 0; i < 4; i++) p[i] = length >> (24 - i * 8);
    p[4] = padding;
    memcpy(p + 5, payload, size);
    random_bytes(p + 5 + size, padding);
    if (c->chacha) {
        nonce_of(number, nonce);
        mbedtls_chacha20_crypt(c->key + 32, nonce, 0, 4, p, p);
        mbedtls_chacha20_crypt(c->key, nonce, 1, length, p + 4, p + 4);
        tag_of(c, nonce, p, 4 + length, p + 4 + length);
    } else {
        if (mbedtls_gcm_crypt_and_tag(&c->gcm, MBEDTLS_GCM_ENCRYPT, length, c->iv, 12, p, 4, p + 4, p + 4, 16, p + 4 + length)) mp_raise_ValueError(MP_ERROR_TEXT("encryption failed"));
        next_iv(c);
    }
    return mp_obj_new_bytes_from_vstr(&v);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(cipher_seal_obj, 3, 4, cipher_seal);

/* size(number, start): from the first 4 bytes, how many the whole packet has; 0: that can't be */
static mp_obj_t cipher_size(mp_obj_t self, mp_obj_t number, mp_obj_t start) {
    struct cipher *c = MP_OBJ_TO_PTR(self);
    uint8_t b[4], nonce[12];
    memcpy(b, exactly(start, 4), 4);
    if (c->chacha) {
        nonce_of(mp_obj_get_int_truncated(number), nonce);
        mbedtls_chacha20_crypt(c->key + 32, nonce, 0, 4, b, b);
    }
    uint32_t length = length_of(b);
    return MP_OBJ_NEW_SMALL_INT(length < 6 || length > PACKET_MAX || length % (c->chacha ? 8 : 16) ? 0 : 4 + length + 16);
}
static MP_DEFINE_CONST_FUN_OBJ_3(cipher_size_obj, cipher_size);

/* open(number, packet): what is in it; None if it isn't the other side's */
static mp_obj_t cipher_open(mp_obj_t self, mp_obj_t number, mp_obj_t packet) {
    struct cipher *c = MP_OBJ_TO_PTR(self);
    size_t size;
    const uint8_t *p = bytes(packet, &size);
    if (size < 4 + 6 + 16 || size > PACKET_MAX + 20 || (size - 20) % (c->chacha ? 8 : 16)) return mp_const_none;
    size_t length = size - 20;
    vstr_t v;
    vstr_init_len(&v, length);
    uint8_t nonce[12], tag[16], wrong = 0;
    if (c->chacha) {
        nonce_of(mp_obj_get_int_truncated(number), nonce);
        tag_of(c, nonce, p, 4 + length, tag);
        for (int i = 0; i < 16; i++) wrong |= tag[i] ^ p[4 + length + i];
        if (wrong) return mp_const_none;
        mbedtls_chacha20_crypt(c->key, nonce, 1, length, p + 4, (uint8_t *)v.buf);
    } else {
        if (mbedtls_gcm_auth_decrypt(&c->gcm, length, c->iv, 12, p, 4, p + 4 + length, 16, p + 4, (uint8_t *)v.buf)) return mp_const_none;
        next_iv(c);
    }
    size_t padding = (uint8_t)v.buf[0];
    if (padding < 4 || padding + 1 > length) return mp_const_none;
    return mp_obj_new_bytes((uint8_t *)v.buf + 1, length - 1 - padding);
}
static MP_DEFINE_CONST_FUN_OBJ_3(cipher_open_obj, cipher_open);

static const mp_rom_map_elem_t cipher_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_seal), MP_ROM_PTR(&cipher_seal_obj) },
    { MP_ROM_QSTR(MP_QSTR_size), MP_ROM_PTR(&cipher_size_obj) },
    { MP_ROM_QSTR(MP_QSTR_open), MP_ROM_PTR(&cipher_open_obj) },
};
static MP_DEFINE_CONST_DICT(cipher_locals, cipher_locals_table);
static MP_DEFINE_CONST_OBJ_TYPE(type_cipher, MP_QSTR_Cipher, MP_TYPE_FLAG_NONE, make_new, cipher_make_new, locals_dict, &cipher_locals);

static const mp_rom_map_elem_t ssh_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR__ssh) },
    { MP_ROM_QSTR(MP_QSTR_x25519), MP_ROM_PTR(&x25519_obj) },
    { MP_ROM_QSTR(MP_QSTR_new_key), MP_ROM_PTR(&new_key_obj) },
    { MP_ROM_QSTR(MP_QSTR_sign), MP_ROM_PTR(&sign_obj) },
    { MP_ROM_QSTR(MP_QSTR_verify), MP_ROM_PTR(&verify_obj) },
    { MP_ROM_QSTR(MP_QSTR_aes_ctr), MP_ROM_PTR(&aes_ctr_obj) },
    { MP_ROM_QSTR(MP_QSTR_bcrypt_pbkdf), MP_ROM_PTR(&bcrypt_pbkdf_obj) },
    { MP_ROM_QSTR(MP_QSTR_Cipher), MP_ROM_PTR(&type_cipher) },
};
static MP_DEFINE_CONST_DICT(ssh_globals, ssh_globals_table);
const mp_obj_module_t ssh_module = { .base = { &mp_type_module }, .globals = (mp_obj_dict_t *)&ssh_globals };
MP_REGISTER_MODULE(MP_QSTR__ssh, ssh_module);
