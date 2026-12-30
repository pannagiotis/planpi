/* The administrator: who may do what isn't allowed to all programs (rights_allow in limits.c).
 *
 * A program never becomes the administrator's by itself. It, or the shell, asks for one line or program to be
 * run with these rights, the user sees exactly which, and types the password. Only the kernel compares it.
 * It is asked for in the text console, by the kernel itself, or by the desktop, which draws the question
 * above everything else. No other program sees the keys.
 *
 * /admin/password holds no password: "pbkdf2-sha256 ROUNDS SALT HASH", made slowly from it, so that trying many
 * takes long. Programs of others can't even read that. */
#include "program.h"

#define FOLDER "/admin"
#define FILE FOLDER "/password"
#define ROUNDS 40000u
#define SHORTEST 6

/* ---- SHA-256, HMAC, PBKDF2 (FIPS 180-4, RFC 8018) ---- */
static const uint32_t K[64] = {
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5, 0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da, 0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85, 0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3, 0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
};
static const uint32_t START[8] = { 0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19 };

static uint32_t turn(uint32_t x, int n) { return x >> n | x << (32 - n); }

static void sha_block(uint32_t h[8], const uint32_t block[16]) {
    uint32_t w[64], v[8];
    for (int i = 0; i < 16; i++) w[i] = block[i];
    for (int i = 16; i < 64; i++)
        w[i] = w[i - 16] + w[i - 7] + (turn(w[i - 15], 7) ^ turn(w[i - 15], 18) ^ w[i - 15] >> 3) + (turn(w[i - 2], 17) ^ turn(w[i - 2], 19) ^ w[i - 2] >> 10);
    memcpy(v, h, sizeof v);
    for (int i = 0; i < 64; i++) {
        uint32_t a = v[7] + (turn(v[4], 6) ^ turn(v[4], 11) ^ turn(v[4], 25)) + ((v[4] & v[5]) ^ (~v[4] & v[6])) + K[i] + w[i];
        uint32_t b = (turn(v[0], 2) ^ turn(v[0], 13) ^ turn(v[0], 22)) + ((v[0] & v[1]) ^ (v[0] & v[2]) ^ (v[1] & v[2]));
        memmove(v + 1, v, 7 * sizeof *v);
        v[4] += a;
        v[0] = a + b;
    }
    for (int i = 0; i < 8; i++) h[i] += v[i];
}

/* What comes after one block that is hashed already: at most 55 bytes. */
static void sha_last(uint32_t h[8], const uint8_t *data, size_t size) {
    uint32_t w[16] = { 0 };
    for (size_t i = 0; i < size; i++) w[i / 4] |= (uint32_t)data[i] << (24 - i % 4 * 8);
    w[size / 4] |= 0x80u << (24 - size % 4 * 8);
    w[15] = (64 + size) * 8;
    sha_block(h, w);
}

/* key: at most 64 bytes, salt: at most 51. The first 32 bytes, as numbers. */
void pbkdf2(const char *key, size_t key_size, const uint8_t *salt, size_t salt_size, uint32_t rounds, uint32_t out[8]) {
    uint32_t inner[8], outer[8], pad[16] = { 0 }, u[8], h[8];
    uint8_t first[64];
    for (size_t i = 0; i < key_size && i < 64; i++) pad[i / 4] |= (uint32_t)(uint8_t)key[i] << (24 - i % 4 * 8);
    for (int i = 0; i < 16; i++) pad[i] ^= 0x36363636;
    memcpy(inner, START, sizeof inner);
    sha_block(inner, pad);
    for (int i = 0; i < 16; i++) pad[i] ^= 0x36363636 ^ 0x5c5c5c5c;
    memcpy(outer, START, sizeof outer);
    sha_block(outer, pad);
    memcpy(first, salt, salt_size);
    memcpy(first + salt_size, "\0\0\0\1", 4);
    memcpy(h, inner, sizeof h);
    sha_last(h, first, salt_size + 4);
    memset(out, 0, 32);
    for (uint32_t n = 0;; n++) {                /* h is the inner hash */
        uint32_t w[16] = { 0 };
        memcpy(w, h, 32);
        w[8] = 0x80000000;
        w[15] = 96 * 8;
        memcpy(u, outer, sizeof u);
        sha_block(u, w);
        for (int i = 0; i < 8; i++) out[i] ^= u[i];
        if (n + 1 >= rounds) break;
        memcpy(w, u, 32);
        memcpy(h, inner, sizeof h);
        sha_block(h, w);
    }
    memset(pad, 0, sizeof pad);
}

/* ---- the file ---- */
static bool bytes_of(const char *hex, uint8_t *out, size_t n) {
    for (size_t i = 0; i < 2 * n; i++) {
        char c = hex[i];
        int v = c >= '0' && c <= '9' ? c - '0' : c >= 'a' && c <= 'f' ? c - 'a' + 10 : -1;
        if (v < 0) return false;
        out[i / 2] = i % 2 ? out[i / 2] | v : v << 4;
    }
    return true;
}

bool admin_has_password(void) { return fs_stat(FILE) != FS_NONE; }

static bool right(const char *password) {
    static const char kind[] = "pbkdf2-sha256 ";
    size_t size;
    char *text = fs_read(FILE, &size), *p = text;
    uint8_t salt[16], known[32];
    uint32_t rounds = 0, made[8], wrong = 0;
    bool ok = text && size > sizeof kind && !memcmp(text, kind, sizeof kind - 1);
    if (ok) {
        for (p += sizeof kind - 1; *p >= '0' && *p <= '9' && rounds < 1000000; p++) rounds = rounds * 10 + *p - '0';
        ok = rounds && *p == ' ' && strlen(p) >= 1 + 32 + 1 + 64 && bytes_of(p + 1, salt, 16) && p[33] == ' ' && bytes_of(p + 34, known, 32);
    }
    kfree(text);
    if (!ok) return false;
    pbkdf2(password, strlen(password), salt, sizeof salt, rounds, made);
    for (int i = 0; i < 32; i++) wrong |= known[i] ^ (uint8_t)(made[i / 4] >> (24 - i % 4 * 8));
    return !wrong;
}

static bool set(const char *password) {
    uint8_t salt[16];
    uint32_t made[8];
    char text[160];
    size_t n;
    random_bytes(salt, sizeof salt);
    pbkdf2(password, strlen(password), salt, sizeof salt, ROUNDS, made);
    n = ksnprintf(text, sizeof text, "pbkdf2-sha256 %u ", ROUNDS);
    for (int i = 0; i < 16; i++) n += ksnprintf(text + n, sizeof text - n, "%02x", salt[i]);
    text[n++] = ' ';
    for (int i = 0; i < 8; i++) n += ksnprintf(text + n, sizeof text - n, "%08x", made[i]);
    text[n++] = '\n';
    fs_mkdir(FOLDER);
    return fs_replace(FILE, NULL, 0, text, n) == 1;
}

/* ---- questions ---- */
struct request { int pid; uint32_t number; bool change; volatile int answer; char text[1024]; };
static struct request requests[4];
uint32_t admin_count;

/* Nothing in there may look like something else: no control characters, and what doesn't fit is said. */
static void show(char *out, size_t cap, const char *text) {
    size_t n = 0, size = strlen(text), room = cap - 48;
    size_t fits = size <= room ? size : room;
    while (fits && fits < size && ((uint8_t)text[fits] & 0xC0) == 0x80) fits--;
    for (; n < fits; n++) out[n] = text[n] == '\n' ? ' ' : (uint8_t)text[n] < ' ' || text[n] == 127 ? '?' : text[n];
    out[n] = 0;
    if (fits < size) ksnprintf(out + n, cap - n, "... and %u more characters", (unsigned)(size - fits));
}

static bool read_secret(const char *question, char out[ADMIN_CAP]) {
    size_t n = 0;
    kprintf("%s", question);
    for (;;) {
        int c = read_key();
        char bytes[4];
        if (!c || c == 3 || c == 4 || c == 27) { kprintf("\n"); return false; }
        if (c == '\n' || c == '\r') break;
        if (c == '\b') { while (n && ((uint8_t)out[--n] & 0xC0) == 0x80) { } continue; }
        if (c < ' ' || c >= KEY_UP) continue;
        int size = utf8_put(c, bytes);
        if (n + size >= ADMIN_CAP) continue;
        memcpy(out + n, bytes, size);
        n += size;
    }
    out[n] = 0;
    kprintf("\n");
    return true;
}

static bool choose(char password[ADMIN_CAP]) {
    char again[ADMIN_CAP];
    for (;;) {
        if (!read_secret("New password for the administrator: ", password)) return false;
        if (utf8_length(password, strlen(password)) < SHORTEST) { kprintf("It needs at least %d characters.\n", SHORTEST); continue; }
        if (!read_secret("The same again: ", again)) return false;
        bool same = !strcmp(password, again);
        memset(again, 0, sizeof again);
        if (same) return true;
        kprintf("These were not the same.\n");
    }
}

/* In the text console. NULL: another password. */
static int in_console(const char *text) {
    char password[ADMIN_CAP];
    int result = START_REFUSED;
    if (text) kprintf("As the administrator: %s\n", text);
    if (admin_has_password()) {
        for (int i = 0; i < 3 && result; i++) {
            if (!read_secret(text ? "Administrator's password: " : "The administrator's password until now: ", password)) break;
            if (right(password)) result = 0;
            else { task_sleep(1000); kprintf("That is not the password.\n"); }
        }
    } else {
        kprintf("The administrator has no password yet. Choose one: it is asked for whenever something\noutside of /home is to be changed.\n");
        result = 0;
    }
    if (!result && (!text || !admin_has_password())) {
        if (!choose(password)) result = START_REFUSED;
        else if (!set(password)) { kprintf("There is no room for it.\n"); result = START_MEMORY; }
        else if (!text) kprintf("The administrator has a new password.\n");
    }
    memset(password, 0, sizeof password);
    return result;
}

/* Asks the user whether text may be done with the administrator's rights; NULL: for another password. 0: yes. */
int admin_ask(char *text, bool heap) {
    bool change = !text;
    static char shown[2][1024];
    if (!task_program() || has_keyboard()) {
        char *mine = shown[!task_program()];    /* only one program has the keyboard, and there is one shell */
        if (text) show(mine, sizeof shown[0], text);
        if (heap) kfree(text);
        return in_console(change ? NULL : mine);
    }
    struct request *r = NULL;
    preempt_disable();
    for (int i = 0; i < 4; i++) if (!requests[i].pid || !task_alive(requests[i].pid)) r = &requests[i];
    if (r && desktop_runs()) {
        r->pid = task_pid();
        r->number = ++admin_count;
        r->answer = 0;
        r->change = change;
        show(r->text, sizeof r->text, text ? text : "");
    } else r = NULL;
    if (heap) kfree(text);
    preempt_enable();
    if (!r) return START_NOBODY;
    task_wake(&activity);
    int answer = 0;
    while (!(answer = r->answer)) {
        if (!desktop_runs() || task_interrupted()) { answer = -1; break; }
        task_sleep(50);
    }
    r->pid = 0;
    return answer == 1 ? 0 : START_REFUSED;
}

/* For the desktop: the oldest question. */
static struct request *oldest(void) {
    struct request *first = NULL;
    for (int i = 0; i < 4; i++) {
        struct request *r = &requests[i];
        if (r->pid && !r->answer && task_alive(r->pid) && (!first || (int32_t)(r->number - first->number) < 0)) first = r;
    }
    return first;
}

bool admin_next(struct admin_question *out) {
    preempt_disable();
    struct request *r = oldest();
    if (r) {
        out->number = r->number;
        out->change = r->change;
        out->first = !admin_has_password();
        strlcpy(out->text, r->text, sizeof out->text);
    }
    preempt_enable();
    return r;
}

int admin_answer(uint32_t number, const char *password, const char *new) {
    struct request *r = oldest();
    if (!r || r->number != number) return ADMIN_GONE;
    if (!password && !new) { r->answer = -1; return ADMIN_YES; }
    bool first = !admin_has_password();
    if (!first && !(password && right(password))) { task_sleep(1000); return ADMIN_WRONG; }
    if (first || r->change) {
        if (!new || utf8_length(new, strlen(new)) < SHORTEST) return ADMIN_SHORT;
        if (!set(new)) return ADMIN_NO_ROOM;
    }
    r = oldest();
    if (!r || r->number != number) return ADMIN_GONE;
    r->answer = 1;
    return ADMIN_YES;
}
